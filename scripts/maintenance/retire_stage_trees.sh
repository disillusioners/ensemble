#!/usr/bin/env bash
# SELF-RETIRING release-stage-tree retire path (Emperor ruling: the class is
# RELEASED FROM G3 — a superseded stage tree is retired BY RULE, not by
# per-event human ruling).
#
# KEEP SET (by ROLE, not by name) — THREE roles:
#   - the CURRENT release's tree        (current-release)
#   - the ROLLBACK TARGET's tree        (rollback-target)
#   - the STAGED, NOT-YET-PROMOTED release's tree (staged-release)
#   current/rollback auto-detect from the install root (`current` symlink +
#   releases/state.json `previous`); overridable via --current / --rollback.
#   The staged role is established by an explicit --staged <tag> flag OR
#   auto-detected from releases/state.json when the release journal records a
#   staged-but-not-promoted release (a `staged` event with no later
#   successful `commit` naming the same tag).  A caller which KNOWS the
#   staged tag MUST pass --staged: the KV claim row (`wt.claim.*` with
#   `state: active` — the LIVE-claim vocabulary; staged-ness is carried by
#   `stage_tag`, never by `state` — plus `release_version`, `stage_tag`,
#   `head_sha` and `owner_instance`) is the authority the ceremony lane
#   writes, and the executor never guesses it.  NO staged release being
#   established is NOT permission to retire — see the successor rule.
#
# SUCCESSOR-PROMOTED REQUIREMENT (fail closed):
#   "Superseded" is PROVEN, never inferred from "not current / not rollback".
#   A tree may be retired only when (a) its tag is neither current,
#   rollback-target nor staged, AND (b) the release journal shows a
#   SUCCESSFUL promote of a release NEWER than the tree's tag.  Absence of
#   that evidence is a named REFUSAL (successor-unproven(...)), never a
#   retirement.
#
# THE CLASS (content-defined, never name-defined — runbook §3): a candidate
#   is a tree that carries BOTH build-provenance sidecars
#   (`dist/ensemble-prod.build-provenance.json` AND
#   `frontend/dist/frontend/browser/index.html.build-provenance.json`) AND
#   is DETACHED at a release tag.  The code was WIDER than the runbook
#   (at-least-one sidecar; detachment not required) — narrowing it is the
#   conservative direction (a narrower class => fewer removals).  The two
#   decision points (DP-1, DP-2) are stated at the check site.
#
# KEEP-RULE CROSS-CHECK (the staged pin vs the release directory):
#   the `staged-release` keep role is granted ONLY IF the staged release's
#   own directory still exists (`<install_root>/releases/<tag>`).  When that
#   directory is ABSENT the tag does NOT get the keep role: it is recorded
#   with the label `staged-release-void` and the reason token
#   `staged-release-dir-absent`, and the tree falls through to the NORMAL
#   ladder (the ladder's verdict stands; the token is a RECORD, not an axis
#   failure).  An UNKNOWN/unreadable install root never drops a keep role.
#
# ABSOLUTE EXCEPTIONS — hard refusals, never overridable by a flag:
#   (a) D4 PROTECT: the tree's HEAD commit is reachable from NO local branch,
#       NO tag, and NO remote-tracking ref — its content exists NOWHERE ELSE.
#   (b) UNPUSHED: `git rev-list --count origin/latest..HEAD` > 0 (PER-TREE
#       truth — never a repo-global count; every tree shares one object store).
#
# OWNERSHIP CENSUS GATE (canonical vocabulary IMPORTED from
# scripts/maintenance/disk_reclaim_eligibility.py — never re-declared):
#   an ownership verdict of OWNED_BY_LIVE_LANE or OWNERSHIP_UNKNOWN REFUSES;
#   OWNED_BY_DEAD_LANE / NOT_OWNED / NOT_APPLICABLE are permissive.  The
#   census rows come from --census <file> (or $ENSEMBLE_WT_CENSUS), a JSON
#   object of `wt.active.*` / `wt.claim.*` KV rows.  A MISSING, UNREADABLE or
#   EMPTY census is an INCOMPLETE read — which is OWNERSHIP_UNKNOWN and a
#   REFUSAL (an empty census read is not proof that nothing is claimed).
#   COMPLETENESS IS ALL-ROWS-PARSED (W4, 2026-12-15): a row that is not an
#   object, or that carries no usable `path`, cannot be evaluated — and it
#   may BE the claim that owns the candidate.  The census summary prints
#   complete(rows=N,skipped=0) or incomplete(unparsed-rows=K/of=N), and ANY
#   skipped row makes the read INCOMPLETE (OWNERSHIP_UNKNOWN ⇒ REFUSE).
#   THE SCOPE MARKER IS A TRUSTED PRODUCER DECLARATION (2026-12-16): the
#   script is DB-free by design and CANNOT verify that the read actually
#   covered the whole table — it trusts the producer's `scope: whole-table`
#   marker.  Only the whole-table read-only SELECT (route (b) in the
#   runbook) may produce it; wrapping a single-partition `shared_meta_kv`
#   read in the marker is FORBIDDEN and is exactly the fail-open the marker
#   exists to prevent.
#
# THE OPERATIONAL CENSUS SOURCE (W3, 2026-12-15): the shared meta KV rows
#   the git lane's Worktree Mode writes — `wt.active.<branch>.<task-id>` and
#   `wt.claim.<slug>` (each carries path/slug/state; `active` = a LIVE
#   claim).  They live in the `shared_context_metadata` table
#   (context_key / meta_key / meta_value JSONB), one partition per dispatch
#   tree; the `shared_meta_kv` tool returns the CURRENT context's rows.
#   Produce the file the script takes with the claim-shape filter —
#   object-valued rows that carry `path` (the wt.* space also holds SCALAR
#   sub-keys such as `…head`; those are not claims):
#
#     psql "$READ_ONLY_DSN" -A -t -c "SET default_transaction_read_only=on" \
#       -c "WITH claim_rows AS (
#             SELECT meta_key, meta_value, context_key
#             FROM shared_context_metadata
#             WHERE (meta_key LIKE 'wt.active.%' OR meta_key LIKE 'wt.claim.%')
#               AND jsonb_typeof(meta_value) = 'object'
#               AND meta_value ? 'path'
#           ),
#           ctx AS (
#             SELECT meta_key, min(context_key) AS context_key,
#                    count(DISTINCT context_key) AS d
#             FROM claim_rows
#             GROUP BY meta_key
#           )
#           SELECT json_build_object(
#             'scope','whole-table',
#             'rows', (SELECT json_object_agg(meta_key, meta_value) FROM claim_rows),
#             'context_keys', (SELECT json_object_agg(meta_key, context_key)
#                              FROM ctx WHERE d = 1),
#             'ambiguous_keys', COALESCE((SELECT json_agg(meta_key) FROM ctx WHERE d <> 1), '[]'::json),
#             'read_at', now()::text
#           )" > /tmp/wt-census.json
#
#   INSTANCE LIVENESS (optional, fail-closed): produce /tmp/wt-instance-status.json:
#     psql "$READ_ONLY_DSN" -A -t -c "SET default_transaction_read_only=on" \
#       -c "SELECT json_build_object('read_at', now()::text, 'source', 'instances',
#             'statuses', json_object_agg(instance_id, status))
#           FROM instances" > /tmp/wt-instance-status.json
#   Then: --instance-status /tmp/wt-instance-status.json (or ENSEMBLE_WT_INSTANCE_STATUS).
#   Decision table: DEAD vocab => DEAD; owner live (in LIVE set) => ALIVE;
#   owner terminal (in TERMINAL set) => DEAD; owner status present but in
#   neither set => UNKNOWN; owner resolved but absent from map => unresolved
#   fallback; owner unresolved/unknown/unreadable => UNKNOWN.  NO state value
#   alone clears a claim except the pre-existing DEAD vocabulary; an
#   unresolved/unreadable owner NEVER yields DEAD.  instance_liveness=None
#   reproduces today's classification byte-for-byte.
#
#   THE REPRODUCTION COMMAND (read-only, dry-run):
#     scripts/maintenance/retire_stage_trees.sh --census /tmp/wt-census.json
#   Measured on the live host 2026-12-15 (PRE-fix figures, recorded for
#   provenance): the CURRENT-context rows (2) gave keep=3 refuse=3
#   retire=14; the WHOLE-TABLE dump (206 claim rows, 56 still `state: active`
#   from finished lanes) gave retire=3 — every tree a stale active row names
#   REFUSES (OWNED_BY_LIVE_LANE).  POST-fix whole-table figures are pending
#   the final gate's read-only run (do not quote the numbers above as
#   current).  Without --census the
#   ownership gate is unavailable(no-census-source) and EVERY non-keep tree
#   refuses (retire=0) — that is correct: a missing census is an incomplete
#   read, and it is why retire>0 requires the file above.
#
# PROCESS CENSUS — THE RULED TRI-STATE (D7 leg a; leader ruling 2026-12-15):
#   an UNREADABLE /proc/<pid>/cwd is UNKNOWN-HELD — never unheld (a process
#   you cannot inspect may be holding the tree).  The scan is classified
#   into exactly THREE states (entries present vs entries inspectable, via
#   the decision core's read_process_table / ProcessTable.complete):
#     * COMPLETE   -> held=no, or held=yes:<pids> when a holder is seen;
#     * PARTIAL    -> the scan RAN but some entries are blind (the NORMAL
#                     state on this host: the privileged /proc scan is not
#                     granted, permanently).  Degrades LOUDLY and does NOT
#                     refuse by itself: the verdict line carries
#                     held=unknown(census-partial) and every RETIRE payload
#                     carries ;census=partial.  NEVER pass-shaped — it must
#                     never read as "no holders".  (PRE-2026-12-15 the
#                     partial state refused every non-keep tree; that
#                     retired nothing forever, which is the state this
#                     instrument exists to fix.)
#     * UNAVAILABLE-> the census could not be read AT ALL: REFUSE, fail
#                     closed (held=unknown(proc-census-unavailable:<err>)).
#   A VISIBLE holder always REFUSES (held=pids:<pids>).
#   --proc-root exists ONLY as a test seam.
#
# THE UID-SCOPED OCCUPANCY LEG (holder census, FAIL-CLOSED — M6 ADDENDUM):
#   the D7 `held=` leg above is the UNSCOPED, cwd-only, tri-state census and
#   it STAYS EXACTLY AS IT IS (a PARTIAL census degrades LOUDLY to
#   held=unknown(census-partial) and is not a refusal by itself).  THIS leg
#   is ADDITIONAL, and it FAILS CLOSED:
#     * SCOPE: the TREE OWNER'S UID (os.stat(<tree>).st_uid).  A pid is IN
#       SCOPE only when its uid equals the owner's.  OTHER-UID PROCESSES
#       ARE OUT OF SCOPE BY CONSTRUCTION OF THIS /PROC LEG — a process
#       running as another uid cannot hold a nea-owned checkout, so it is
#       neither a holder nor a blind spot.  That is what makes a COMPLETE
#       scan possible on this host, whose root-owned /proc entries are
#       permanently unreadable to an unprivileged run: the blind spot is out
#       of scope, not inside it.  QUALIFIED (2026-12-17): that sentence is
#       TRUE OF THE /PROC LEG — it is a SCOPE rule, not a completeness proof
#       for the whole process table.  The PRIVILEGED LSOF LEG below is
#       ALL-UID and is what makes the census complete for every uid.
#     * LEGS: cwd + exe + EVERY /proc/<pid>/fd/* link + the maps file + the
#       cmdline (absolute-path tokens only).  The exe/fd/maps/cmdline legs
#       close the ENSEMBLE-49 blind spot: a tree-local interpreter is not
#       anybody's cwd, so a cwd-only scan cannot see it.
#     * VERDICT: held | not-held | unknown, per candidate — `occupancy=<verdict>`
#       on the text line, and occupancy / occupancy_reason / occupancy_pids
#       per candidate in --json.  In TEXT mode the REASON is pid/fd-bearing
#       (volatile), so it goes to STDERR on a per-candidate
#       `occupancy-detail: <path> occupancy=<verdict> reason=<detail>` line;
#       stdout keeps only the stable verdict token (D7 leg d/e).
#     * THE FRONT-DOOR RULING (2026-12-16): a pid that would be UNKNOWN (leg
#       read errors, or an undeterminable uid) is classified by its CGROUP,
#       never by its command name.  A pid whose EVERY cgroup hierarchy line
#       resolves under the tree owner's
#       user.slice/user-<uid>.slice/user@<uid>.service/init.scope — the user
#       systemd manager and its PAM helper, which can never hold a checkout —
#       is OUT OF SCOPE, like an other-uid process.  ANY other unreadable
#       same-uid process (and any pid whose cgroup is itself unreadable) is
#       UNKNOWN => REFUSE, the reason naming pid + comm + cgroup.
#     * A HOLD SOURCE THAT CANNOT BE PARSED IS NOT A CLEAR (F1): a non-empty
#       cwd/exe/fd/maps/cmdline source that fails to normalise (interior
#       whitespace) is an UNKNOWN leg (`...:unparseable-path`), never a
#       silent skip — and an unparseable TREE path stays UNKNOWN
#       (`tree-path-unparseable`).
#     * the scanner's OWN process tree (itself, its direct children, its
#       ancestors) is EXCLUDED: a scan must never hold itself.
#     * THE M9 ROOT-PREDICATE RULING (2026-12-17): a tree is HELD iff a
#       resolved hold source (realpath BOTH sides, symlink-resolved) is AT
#       or BELOW the tree's REAL root.  The former ANCESTOR-CWD CLAUSE (a
#       process whose cwd is an ANCESTOR of the tree holds it) is DELETED —
#       a cwd STRICTLY ABOVE the tree root (`/`, `/home`, `/home/nea`) NEVER
#       holds it, no special case anywhere; a cwd/fd LINK ending in
#       ` (deleted)` is a CLEAR.
#
# THE PRIVILEGED LSOF LEG — THE COMPLETENESS LEVER (FACT 3, M6 ADDENDUM,
#   2026-12-17; PRIMARY):
#   the uid-scoped /proc leg is COMPLETE FOR THE OWNER'S UID (scope ruling +
#   cgroup ruling) but a foreign-uid process is excluded BY CONSTRUCTION,
#   not because it was SEEN.  This leg closes that hole — it is ALL-UID and
#   covers TWO dimensions with TWO captures, taken ONCE per decision pass
#   (never per candidate):
#     * cwd dimension:         `sudo -n lsof -a -d cwd -Fpn`
#     * open-files dimension:  ONE GLOBAL `sudo -n lsof -Fpn`, parsed in
#       Python and filtered against the tree with the same containment
#       helper.
#     * `+D <dir>` IS FORBIDDEN — NEVER USE +D: it re-walks the directory
#       tree per process and TIMED OUT at 90 s on this host.  The global
#       capture is parsed in Python instead.
#     * THE RC=1 GOTCHA (stdout and stderr are captured SEPARATELY):
#       rc=1 with EMPTY stderr = complete / no holders; rc=1 WITH stderr
#       content (e.g. `lsof: WARNING: can't stat(...)`) = ERROR => UNKNOWN;
#       rc>=2 / timeout = ERROR.  "exits 0 => complete" is wrong as a
#       standalone signal — which is why stderr is read at all.
#     * A `sudo -n -l lsof` probe runs first (one cheap authorization check
#       per pass): a refused probe is `lsof-refused:rc=N` — an ERROR capture
#       (the leg is unavailable and UNKNOWN refuses; the /proc leg's HOLDERS
#       are still named — HELD outranks UNKNOWN in the merge).
#     * the scanner's own process tree — self, ancestors, and TRANSITIVE
#       descendants (the sudo/lsof children this capture spawns) — is
#       EXCLUDED, exactly like the /proc leg's own tree.
#   THE STRICT MERGE (core merge_occupancy_legs): HELD if EITHER leg finds a
#   holder (pids unioned); UNKNOWN if EITHER leg is unknown (an lsof capture
#   error never reads as "no holder", and an lsof success never masks a /proc
#   leg error — and vice versa); NOT_HELD ONLY when BOTH legs are COMPLETE
#   and holder-free.  The /proc scan ALWAYS runs — it is the fallback
#   evidence and the OWNER-UID authority (cwd+exe+fd+maps+cmdline, legs lsof
#   does not read); when the lsof leg cannot deliver, its holders still
#   refuse and the census goes UNKNOWN (fail closed, LOUD on stderr).
#   SEAMS: `--lsof-fixture <file>` (TEST SEAM ONLY) drives a synthetic
#   capture; under `--proc-root <root> != /proc` (TEST SEAM ONLY) the
#   privileged leg CANNOT be driven (it reads the real host, not the
#   fixture) and ABSTAINS — the fallback decides alone, the abstention is
#   LOUD on stderr, and a seam run is never a prod receipt.
#
# THE PER-REMOVAL OCCUPANCY GATE (FACT 2, M6 ADDENDUM, 2026-12-17):
#   evaluate_tree is PERMISSIVE on occupancy: the process census is
#   PERMANENTLY partial on this host in the UNSCOPED D7 sense, and an
#   occupancy refusal inside evaluate_tree would pin retire=0 forever.  The
#   occupancy verdict is still COMPUTED and RECORDED per candidate
#   (`occupancy=` on the text line, the STDERR `occupancy-detail:` line, and
#   occupancy / occupancy_reason / occupancy_pids in --json) — but it is NOT
#   a refusal there, and `occupancy-held(...)` / `occupancy-unknown(...)`
#   are NEVER appended to `reasons`.  THE REFUSAL LIVES HERE INSTEAD, in the
#   --apply loop, between the fresh re-decision and the `git worktree
#   remove` subprocess: a tree the fresh pass still calls RETIRE is removed
#   ONLY when ITS per-removal occupancy — the fresh pass's OWN census (the
#   privileged lsof leg PRIMARY, the uid-scoped /proc leg FALLBACK, merged
#   STRICTLY, ONE cached capture per pass) — is COMPLETE and HOLDER-FREE.
#   Otherwise the gate prints
#       REFUSE(now-occupancy-unknown) <path> reason=held:<detail>|unknown:<detail>
#   on STDERR, sets rc=4, and the tree is NEVER removed.  The `now-` marks
#   the fresh re-decision at the moment of removal; the token is DISTINCT
#   from the dry-run `occupancy=<verdict>` classification (which still
#   prints, and refuses nothing).  The reason is SPACE-FREE and says whether
#   the gate refused because the census was HELD or UNKNOWN.  NOTHING else
#   in the apply loop changed: the fresh verdict must still be RETIRE,
#   non-RETIRE still prints `REFUSE(now-{why})`, and the removal is still
#   `git worktree remove` only, never --force.
#   THE VOCABULARY-UNAVAILABLE REFUSAL is NOT an occupancy verdict and
#   STAYS in evaluate_tree: a failed canonical import is a FAIL-CLOSED
#   event, so the ladder carries `vocabulary-unavailable(<detail>)` — a dry
#   run must never read as permissive when the vocabulary is missing (the
#   occupancy tokens that used to carry this refusal moved to the gate; the
#   space-free F2 sanitisation applies to BOTH sites).
#
# RELEASE JOURNAL — LIVE WINDOW + ROTATED ARCHIVES (D7 leg c, 2026-12-15):
#   the promote events rotate OUT of releases/state.json's live history into
#   releases/journal-history/*.json (the `history_rotated` events); a
#   journal walk that reads only the live window finds NO successful promote
#   and refuses everything (`successor-unproven(no-successful-promotion-in-
#   journal)` measured on the real install).  The walk now covers the live
#   history PLUS every readable archive (sorted; unreadable archives are
#   counted loudly, never silently dropped).  A `staged` row whose tag is
#   OLDER than a successful promote is STALE — it no longer grants the
#   staged-release keep role (the successor proof supersedes the pin; the
#   tree falls to the normal ladder, which then proves the successor).
#
# POINTER-COPY GUARD (D14, 2026-12-15): a tree whose own `.git` is a FILE
#   naming a DIFFERENT registered worktree's admin dir is a second door
#   into a protected tree (the /tmp/tmp.YdAEIwlEMC class: a copied stage
#   tree whose .git still points at the ORIGINAL worktree's gitdir).  Its
#   tag/role identity resolved through a FOREIGN gitdir is untrusted, so
#   the tree gets NO keep role and is REFUSED outright —
#   pointer-copy(.git-points-elsewhere:<target>) — never removed, never
#   trusted.
#
# RETIRE-LINE PAYLOAD (D7 leg c, 2026-12-15): a RETIRE verdict carries the
#   evidence the D7 bars evaluate — the proving promote EVENT (name +
#   successor tag + ts + journal detail), the journal SOURCE FILE it was
#   read from, and the git ancestry (the tree's full HEAD sha + its tag) —
#   on the RETIRE line (`retire-proof=...`) and in the JSON record
#   (`retire_proof`).  All payload fields are journal/registry facts
#   (stable across runs); the DECISION-time timestamp is deliberately NOT
#   on stdout (byte-identity leg).
#
# STDOUT BYTE-IDENTITY (D7 leg d/e, 2026-12-15): in the DEFAULT TEXT mode
#   the VOLATILE census counters (proc inspected/of/unreadable numbers) go
#   to STDERR, never stdout — and so does the per-candidate occupancy
#   REASON (`occupancy-detail: ...`, pid/fd-bearing), while the stable
#   `occupancy=<verdict>` token stays on the text line.  Two runs over the
#   same input print byte-identical stdout (the summary counts are the
#   verdict's own counters and stay).  --json mode is the MACHINE CONTRACT
#   and carries those SAME counters INSIDE the JSON payload on stdout BY
#   DESIGN (proc_census.inspected/present/unreadable, occupancy_reason —
#   test-pinned); a structured field in the payload is not a byte-identity
#   violation.
#
# S6 PRE-APPLY ATTESTATION CAPTURE (2026-12-21, anomaly 08a7b310): retention
#   evicts `releases/<ver>` INSIDE the promote window BEFORE the post-promote
#   close gate runs (r4: the v0.32.112 promote committed 17:43:55Z and
#   `releases/v0.32.109` was retention-evicted 17:44:12Z — 17 s later), so for
#   the just-superseded release the S6 "receipt first" source
#   (`releases/<ver>/manifest.json` -> `stage_provenance`) is ALREADY GONE and
#   the close proceeds on the SIDECARS only.  A retire run that removed the
#   tree without copying the sidecar facts destroyed them — artifact_sha256 /
#   build_at / build_tool / git_head are unrecoverable after the removal
#   (r3 hit 4 trees, r4 hit 1).  THE FIX: for every RETIRE tree whose S6
#   receipt is ABSENT (the runbook's own predicate — a MISSING, UNREADABLE or
#   block-less manifest counts as absent; the block is present only when it is
#   a NON-EMPTY object), the executor CAPTURES BEFORE REMOVAL — immediately
#   after the per-removal occupancy gate clears and BEFORE
#   `git worktree remove`:
#     * the record `<evidence-dir>/<tree-basename>/s6-attestation.json`
#       (schema s6-attestation-v1, `.tmp` + os.replace) plus BOTH sidecar
#       copies at their TREE-RELATIVE paths under the same directory, each
#       with its sha256 and its parsed fields verbatim; a MISSING sidecar is
#       recorded `absent` explicitly and NEVER blocks the removal.
#     * `build-identity=UNPROVEN` (attribution S2b) is UNCHANGED — the
#       capture only makes it EVIDENCED.
#     * `--evidence-dir PATH` (env `ENSEMBLE_RETIRE_EVIDENCE_DIR`): in
#       --apply the DEFAULT is
#       `<install_root>/data/evidence/stage-tree-retire-<YYYYMMDD>/`; a
#       dry-run PREVIEW is written ONLY when the dir is given EXPLICITLY
#       (`s6-attestation-preview:` on stderr, apply=False; nothing on stdout —
#       stdout stays byte-identical with vs without the flag).
#     * FAIL CLOSED: in --apply a receipt-absent RETIRE tree whose
#       attestation cannot be WRITTEN is
#       `REFUSE(now-attestation-unwritable) <path> reason=<space-free err>`
#       on STDERR, rc=4, and NOTHING is removed for that tree.
#
# S2-O3 — THE CREATOR-GONE OWNERSHIP LEG (2026-12-27, board wi-ff6db29c,
#   anomaly 7523dbbd): the Close Gate's S2 has TWO ownership legs (S2-O1 the
#   creation receipt, S2-O2 the claim row) and NEITHER can hold for a tree
#   whose creating lane is GONE and which wrote NO claim row: the devops cut
#   lanes write NO `wt.claim.*` row (none since 2026-12-26), so the house
#   executor classifies such trees ownership=OWNERSHIP_UNKNOWN (the census
#   read is INCOMPLETE — a partition-scoped read is not a whole-table read)
#   and REFUSES them.  S2-O3 is the THIRD ownership leg — the CREATOR-GONE
#   attribution.  Ownership IS established for a tree with no live-lane claim
#   when ALL FOUR legs hold:
#     (i)   REGISTRY ATTRIBUTION — the tree is REGISTERED in
#           `git worktree list --porcelain` and its recorded branch/HEAD TIES
#           to the recorded owner row (head_sha equality, or branch
#           equality, or a DETACHED tree sitting AT the owner branch's tip);
#     (ii)  CREATOR INSTANCE TERMINAL — the owner instance named by the
#           census row (wt.active.<branch>.<task-id> / wt.claim.<slug>) is
#           confirmed TERMINAL by the read-only instance-status input (the
#           OWNER-LIVENESS LEG's `owner_terminal:<status>` token);
#     (iii) S1 DONE-PURPOSE — that version's promote COMPLETED (the release
#           journal proves a successful promote of the tree's OWN tag);
#     (iv)  S4 UNOCCUPIED — no live process holds the tree (the merged
#           occupancy census says not-held).
#   ANY failing leg REFUSES with a DISTINCT token — never conflated with the
#   existing S2 reasons (no-claim-row / claim-row-lacks-release /
#   claim-row-stale), and never conflated with each other:
#     wt-stage-refuse: path=<path> guard=S2 reason=creator-not-terminal
#     wt-stage-refuse: path=<path> guard=S2 reason=registry-attribution-absent
#     wt-stage-refuse: path=<path> guard=S2 reason=purpose-not-done
#     wt-stage-refuse: path=<path> guard=S4 reason=tree-occupied
#     wt-stage-refuse: path=<path> guard=S4 reason=occupancy-unknown
#   The leg is consulted ONLY when the ordinary ownership gate refused with
#   OWNERSHIP_UNKNOWN: a LIVE lane's claim is never overridden by it, and a
#   DEAD-lane verdict never needs it.  It establishes OWNERSHIP ONLY — it
#   never relaxes any other axis (D4, unpushed, dirty, the successor proof
#   and the per-removal occupancy gate all still stand).
#
# THE SINGLE-TREE CLOSE PATH (`--close <path>`, 2026-12-27): the SAME ladder
#   (S1-S6, the same gate, the same refusal vocabulary) for ONE tree, so ANY
#   lane — not only the executor's own whole-class --apply pass — closes a
#   stage tree with the SAME evidence:
#     * the PRE-APPLY S6 ATTESTATION is captured for EVERY close (not only
#       for a receipt-absent tree) — a MISSING sidecar is recorded `absent`
#       and never blocks; an UNWRITABLE attestation is FAIL-CLOSED (rc=4,
#       `wt-stage-refuse: … guard=S6 reason=attestation-unwritable`);
#     * the DIRTY SET is captured as evidence BEFORE the removal (a dirty
#       tree refuses with git's own rc=128 — the dirty set IS the evidence);
#     * the removal is `git worktree remove` WITHOUT --force — never
#       `rm -rf`, never `git clean`;
#     * the house RECEIPT line is emitted (wt-stage-close: …) with the
#       registry before/after counts; the receipt's `git_head` RESOLVES a
#       SYMBOLIC head ref (`ref: refs/heads/…` is not a sha — POK
#       wt-receipt-01);
#     * the OWNERSHIP AUTHORITY is resolved BEFORE the S4 gate, the S6
#       attestation or the removal, and it is REFUSAL-ONLY (2026-12-28):
#       the GENERIC reclaim contract's permissive NOT_OWNED never carries a
#       close — a tree with NO owner-bearing census row at all refuses
#       (guard=S2, reason=no-claim-row), and a `wt.claim.*` row for the path
#       that lacks `release_version`/`stage_tag` (or carries other values)
#       refuses with reason=claim-row-lacks-release, one whose `head_sha`
#       does not match the tree's HEAD with reason=claim-row-stale.  The row
#       is NEVER silently refreshed;
#     * the RECEIPT NAMES THE OWNERSHIP LEG that carried the close —
#       `ownership-leg=S2-O2` ONLY on a DEAD-LANE verdict carried by an
#       owner-bearing census row, or
#       `ownership-leg=S2-O3(owner=<instance[:8]>,registry=<path>)` ONLY
#       when the creator-gone leg ESTABLISHED it.  NEVER `-`, NEVER null: a
#       close whose leg cannot be established REFUSES (guard=S2,
#       reason=ownership-leg-undetermined) and removes NOTHING — a receipt
#       without a leg is a bug, not a receipt.  S2-O1 IS NOT A VERDICT
#       HERE: the executor never reads the journal, so it never emits that
#       leg (S2-O1 is an OPERATOR check — see the runbook §S2-O1);
#     * the KV ROW ACTION is PRINTED and RECORDED — the RETIRE-EXECUTOR
#       shape (SHAPE B: `UPDATE shared_context_metadata SET meta_value =
#       jsonb_set(meta_value,'{state}','"retired"') WHERE id = <row id>
#       AND meta_key = '<key>';` — the row's OWN id, the row KEPT for
#       audit — POK wt-claim-01), NEVER the git lane's Worktree-Mode
#       delete shape and NEVER a bulk delete: the executor stays DB-free.
#       When the census row carries no id, the action is marked
#       `id=unresolved` and its PRINTED statement is the exact RESOLUTION
#       SELECT ALONE (labeled `statement-kind=resolution-select`) — ONE
#       executable statement, never a SELECT+UPDATE concatenation; the
#       shape-B UPDATE rides the action as `followup_statement`;
#     * the KV ACTION NAMES ITS EXECUTOR AND SEAT — `ens_db_repair_execute`
#       (the ONLY in-house DML verb that can reach a FOREIGN partition;
#       `shared_meta_kv`'s context_key auto-resolves to the CALLER) and
#       the `maintenancer` seat (the only seat holding `ens-db`) — with the
#       verb's THREE GATES and its `repair_log` receipt.  Every action
#       stays `status=pending-executor` until a receipt exists
#       (`--kv-receipt <token>`); the close receipt carries `kv_receipt`
#       (null until one exists);
#     * the POST-CLOSE VERIFICATION LEG re-reads the census rows for the
#       closed path and flags every row that is STILL `active` on STDERR
#       as `wt-stage-kv-overdue: path=… key=… state=active
#       reason=kv-retire-overdue`, and records `kv_retire_overdue` in the
#       close receipt: the removal succeeded, the retire did not, and the
#       debt is VISIBLE, never silent.  (2026-12-28) A row covered by an
#       EXECUTOR RECEIPT (`--kv-receipt <token>`) is NOT overdue — the
#       static census cannot see the committed jsonb_set — it is recorded
#       as `wt-stage-kv-reconciled: … reason=executor-receipted(…)` and the
#       receipt's `kv_retire_verification` field says which it was
#       (executor-receipted / pending-executor / settled / unverified).
#
# THE RECEIPT-ATTACH MODE (`--attach-receipt <path>`, v0.33.6 item-2a): a
#   close receipt can only be written BY the close (`--close` refuses a
#   de-registered tree at guard=S2 reason=registry-attribution-absent, long
#   before its receipt write), so a tree removed by ANOTHER lane — or whose
#   close was interrupted — leaves NO machine receipt.  This mode writes the
#   missing evidence as a DISTINCT RECORD KIND:
#     * the file is `attach-receipt.json` — NEVER `close-receipt.json` — in
#       the SAME evidence-dir family
#       (`<install_root>/data/evidence/stage-tree-close-<YYYYMMDD>/`,
#       overridable with `--evidence-dir PATH`);
#     * the stdout token is `wt-stage-attach:` — never `wt-stage-close:`;
#       a refusal keeps the house `wt-stage-refuse:` line, rc=4, NOTHING
#       written;
#     * the record carries `"record_kind": "attach-receipt"`, `"rc": null`,
#       `"closed_at": null`, `"registry": {"before": null, "after": null}`,
#       and `"script": {path, sha256, mode: "attach"}` — the close path's
#       script dict gains `mode: "close"` so the two record kinds stay
#       distinguishable by the file name, the `record_kind` field, the
#       nulls and the stdout token;
#     * EVERY operator-supplied value is an ASSERTION, never provenance:
#       `--claim-row-key KEY` + `--claim-row-id ID` (the RESOLVED
#       `shared_context_metadata.id` — a PAIR: either without the other
#       refuses), `--ownership-leg TOKEN` (VALIDATED: exactly `S2-O2`, or
#       `S2-O3(owner=<8 chars|unknown>,registry=<path>)` with registry ==
#       the receipt's path — the emitter's own shapes; an empty, unknown or
#       malformed token refuses), optional `--version V` (no leading v) and
#       `--git-head SHA`; a kv action REQUIRES `--kv-receipt TOKEN` (the
#       executor's `repair_log` id) and records it verbatim;
#     * the receipt is ANCHORED to at least one artefact the mode verified
#       ITSELF (realpath + sha256 computed by the mode — the operator
#       cannot supply them): the close evidence's own files found under
#       `<evidence-dir>/<tree-basename>/` (`close-receipt.json` /
#       `s6-attestation.json`) and/or the release manifest for `--version`
#       (`<install_root>/releases/v<V>/manifest.json`).  A claimed-but-
#       absent artefact REFUSES (rc=4); with NO anchor at all, refuse;
#     * `build_identity` is called with an EMPTY sidecar set — always
#       UNPROVEN; an operator-supplied hash is NEVER fed to it;
#     * what the mode CANNOT resolve is recorded, never fabricated:
#       `s2o3` is the not-consulted record (an `S2-O3` token is recorded
#       verbatim while `s2o3` stays not-consulted — the per-leg detail
#       cannot be re-verified against a gone tree); `git_dirty`,
#       `dirty_paths`, `build_at`, `build_tool`, `binary_sha256`,
#       `fe_sha256`, `rb_source` are null (`attestation` is the path of an
#       existing attestation file if one is found, else null);
#       `kv_retire_verification` is "unverified"; `kv_retire_overdue` is
#       null;
#     * the mode NEVER removes a tree, NEVER runs `git worktree remove` or
#       `prune`, NEVER touches the live payload (no `releases/**` write,
#       no `.env` write, NO DB write), NEVER runs the KV verb — the shape-B
#       statement is recorded for the executor, never executed — and NEVER
#       opens the `--close` path.  It writes ONLY under the evidence dir.
#
# PER-TREE VERIFICATION, all axes recorded per candidate:
#   clean/dirty  (git status --porcelain)   — dirty is REPORTED and REFUSED
#               by default (dirt may be the only copy of someone's work)
#   pushed/unpushed (per-tree count, named in the refusal)
#   held/unheld  (live process cwd under the path; own pid excluded; cwd leg
#               only — the exe leg is unreliable for venv interpreters)
#   D4           (content exists elsewhere: reachable from branch/tag/remote)
#   ownership    (lane-ownership census verdict)
#   successor    (a later release proven promoted)
#
# TAG-LINEAGE (POK disk-03) STANDS: reachable-from-a-tag IS exists-elsewhere,
# so a superseded tree may be retired even if UNMERGED — the rule never
# refuses on "unmerged into latest" alone.
#
# MECHANICS: enumeration is `git worktree list --porcelain` (EXACT registered
# paths).  Removal is `git worktree remove <path>` ONLY — never `rm -rf`,
# never bare, NEVER `git worktree prune`.  No `--force`.  Immediately before
# any removal the FULL decision is re-computed fresh (roles, journal, both
# censuses, all axes) and only a still-RETIRE tree is acted on — and THEN
# the PER-REMOVAL OCCUPANCY GATE (FACT 2) decides once more, on the fresh
# pass's own census, before the removal subprocess runs.
#
# SELF-RETIRING: the whole-class pass is non-interactive and drivable by an
# event.  DEFAULT IS DRY-RUN; --apply makes it act.  --ceremony-closed is
# accepted as a legacy no-op — it is NOT required to act; the pre-ceremony
# protection is the staged-release ROLE plus the successor-promoted proof,
# not a handshake flag.
#
# EVENT THAT SHOULD CALL IT: a successful promote that supersedes a tree.
# Resolve the outcome with promote_outcome.py (TERMINAL event — Fixture 7)
# and on terminal `commit` run:
#     scripts/maintenance/retire_stage_trees.sh --apply --staged <next-tag> \
#         --census <wt-claim-census.json>
#
# Usage:
#   retire_stage_trees.sh [--repo PATH] [--install-root PATH]
#                         [--current TAG] [--rollback TAG]
#                         [--staged TAG]... [--census FILE]
#                         [--instance-status FILE]
#                         [--proc-root PATH (TEST SEAM ONLY)]
#                         [--lsof-fixture FILE (TEST SEAM ONLY)]
#                         [--pid-probe-fixture FILE (TEST SEAM ONLY)]
#                         [--evidence-dir PATH]
#                         [--apply] [--json] [--ceremony-closed]
#                         [--close PATH]        # SINGLE-TREE CLOSE (see above)
#                         [--kv-receipt TOKEN]  # the executor's KV-retire
#                                                # receipt (repair_log id)
#                         [--attach-receipt PATH]
#                                               # RECEIPT-ATTACH for an
#                                               # already-gone tree (see
#                                               # above), with:
#                         [--claim-row-key KEY] [--claim-row-id ID]
#                         [--ownership-leg TOKEN]
#                         [--version V] [--git-head SHA]
set -euo pipefail

REPO="${ENSEMBLE_REPO:-/home/nea/ensemble-src}"
INSTALL_ROOT="${ENSEMBLE_INSTALL_ROOT:-/home/nea/agents-ensemble}"
CURRENT=""
ROLLBACK=""
STAGED=""
CENSUS="${ENSEMBLE_WT_CENSUS:-}"
INSTANCE_STATUS="${ENSEMBLE_WT_INSTANCE_STATUS:-}"
INSTANCE_STATUS_CLI=""
# S6 PRE-APPLY ATTESTATION CAPTURE (2026-12-21, anomaly 08a7b310): the
# evidence dir the attestation record + sidecar copies are written to.  Empty
# means "derived" in --apply (<install_root>/data/evidence/
# stage-tree-retire-<YYYYMMDD>/) and "no preview" in a dry run (a dry run
# writes NOTHING without an explicit dir — the real-inventory canary must
# stay read-only).
EVIDENCE_DIR="${ENSEMBLE_RETIRE_EVIDENCE_DIR:-}"
PROC_ROOT="/proc"
# THE LSOF-FIXTURE SEAM, PROVENANCE-TRACKED (M12 residual b, 2026-12-17):
# `ENSEMBLE_LSOF_FIXTURE` is an AMBIENT environment variable — a prod env
# carrying it would substitute a synthetic all-uid capture and, with a
# NOT_HELD /proc leg, let the per-removal gate CLEAR a real removal.  THE
# GUARD (fail closed): the ENV-derived value is honoured ONLY outside
# --apply; in --apply mode a SET env var is a HARD-REFUSE — named
# `lsof-fixture-env-in-apply-mode`, rc=78, remove nothing — checked in the
# shell BEFORE the embedded python starts, so no apply-mode run is ever
# influenced by the ambient variable.  The explicit `--lsof-fixture` ARG is
# a deliberate act (the dry-run tests drive it) and keeps working in every
# mode; the ARG wins over the ENV value when both are present.
LSOF_FIXTURE_ENV="${ENSEMBLE_LSOF_FIXTURE:-}"
LSOF_FIXTURE_CLI=""
PID_PROBE_FIXTURE_CLI=""
APPLY=0
JSON=0
# THE SINGLE-TREE CLOSE PATH (--close <path>, 2026-12-27): close ONE stage
# tree under the SAME S1-S6 gate, with the SAME evidence (the pre-apply S6
# attestation, the house receipt line, the printed KV row action).  Empty
# means "the whole-class pass" (unchanged behaviour).
CLOSE_PATH=""
# THE EXECUTOR'S RECEIPT for the KV retire (--kv-receipt <token>): the
# `repair_log` id (or the read-back) the applying lane's
# `ens_db_repair_execute` call produced.  The executor is DB-free and NEVER
# runs the verb, so this is EMPTY by default — the close receipt then
# carries `kv_receipt: null` and every kv action stays
# `status=pending-executor` until a receipt exists.
KV_RECEIPT=""
# THE RECEIPT-ATTACH MODE (--attach-receipt <path>, v0.33.6 item-2a): write a
# receipt-attach record for an ALREADY-GONE tree — one removed by another
# lane, or whose close was interrupted, so NO close receipt exists.  The
# claim-row key/id and the ownership leg are EXPLICIT OPERATOR INPUTS (the
# executor cannot read another lane's partition), validated but never
# re-derived; --version / --git-head are optional assertions.
ATTACH_RECEIPT=""
CLAIM_ROW_KEY=""
CLAIM_ROW_ID=""
OWNERSHIP_LEG=""
ATTACH_VERSION=""
ATTACH_GIT_HEAD=""
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo) REPO="$2"; shift 2 ;;
    --install-root) INSTALL_ROOT="$2"; shift 2 ;;
    --current) CURRENT="$2"; shift 2 ;;
    --rollback) ROLLBACK="$2"; shift 2 ;;
    --staged) STAGED="${STAGED:+${STAGED},}$2"; shift 2 ;;
    --census) CENSUS="$2"; shift 2 ;;
    --instance-status) INSTANCE_STATUS="$2"; INSTANCE_STATUS_CLI="$2"; shift 2 ;;
    --proc-root) PROC_ROOT="$2"; shift 2 ;;   # TEST SEAM ONLY — never in prod
    --lsof-fixture) LSOF_FIXTURE_CLI="$2"; shift 2 ;;   # TEST SEAM ONLY — never in prod
    --pid-probe-fixture) PID_PROBE_FIXTURE_CLI="$2"; shift 2 ;;   # TEST SEAM ONLY — never in prod
    --evidence-dir) EVIDENCE_DIR="$2"; shift 2 ;;
    --close) CLOSE_PATH="$2"; shift 2 ;;
    --kv-receipt) KV_RECEIPT="$2"; shift 2 ;;
    --attach-receipt) ATTACH_RECEIPT="$2"; shift 2 ;;
    --claim-row-key) CLAIM_ROW_KEY="$2"; shift 2 ;;
    --claim-row-id) CLAIM_ROW_ID="$2"; shift 2 ;;
    --ownership-leg) OWNERSHIP_LEG="$2"; shift 2 ;;
    --version) ATTACH_VERSION="$2"; shift 2 ;;
    --git-head) ATTACH_GIT_HEAD="$2"; shift 2 ;;
    --apply) APPLY=1; shift ;;
    --json) JSON=1; shift ;;
    --ceremony-closed) shift ;;   # legacy no-op — NOT required to act
    --help|-h) sed -n '1,515p' "$0"; exit 0 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

# ── THE APPLY-MODE FIXTURE GUARD (M12 residual b) — fail closed, first ────
# In --apply mode the ENV-derived fixture seam is a HARD-REFUSE: a prod
# environment carrying ENSEMBLE_LSOF_FIXTURE must never be able to force
# NOT_HELD and clear a real removal.  This fires BEFORE any repo/install-
# root contact — nothing is read, nothing is removed.  The explicit
# --lsof-fixture ARG is not covered (deliberate act, tests drive it in
# dry-run); the ARG still wins over the ENV value when both are set.
LSOF_FIXTURE="${LSOF_FIXTURE_CLI:-${LSOF_FIXTURE_ENV}}"
# THE CLOSE PATH IS AN ACTION PATH: `--close <path>` REMOVES a tree, so the
# ENV-derived fixture seam is refused there exactly as in --apply mode.
if [[ ( "$APPLY" == 1 || -n "$CLOSE_PATH" ) && -n "$LSOF_FIXTURE_ENV" ]]; then
  echo "REFUSE(lsof-fixture-env-in-apply-mode): ENSEMBLE_LSOF_FIXTURE is set in an action run (--apply / --close) — the ENV-derived fixture seam must never influence a real action run (it could force NOT_HELD and clear a removal). Unset the variable, or drop --apply/--close." >&2
  exit 78
fi

if [[ -z "$CURRENT" ]]; then
  if [[ -L "$INSTALL_ROOT/current" ]]; then
    CURRENT="$(basename "$(readlink -f "$INSTALL_ROOT/current")")"
  elif [[ -f "$INSTALL_ROOT/releases/state.json" ]]; then
    CURRENT="$(python3 -c "import json;print(json.load(open('$INSTALL_ROOT/releases/state.json')).get('current',''))")"
  fi
fi
if [[ -z "$ROLLBACK" && -f "$INSTALL_ROOT/releases/state.json" ]]; then
  ROLLBACK="$(python3 -c "import json;print(json.load(open('$INSTALL_ROOT/releases/state.json')).get('previous',''))")"
fi

python3 - "$REPO" "$CURRENT" "$ROLLBACK" "$STAGED" "$APPLY" "$JSON" \
          "$INSTALL_ROOT" "$CENSUS" "$PROC_ROOT" "$SCRIPT_DIR" \
          "$LSOF_FIXTURE" "$INSTANCE_STATUS" "$INSTANCE_STATUS_CLI" "$PID_PROBE_FIXTURE_CLI" \
          "$EVIDENCE_DIR" "$CLOSE_PATH" "$KV_RECEIPT" \
          "$ATTACH_RECEIPT" "$CLAIM_ROW_KEY" "$CLAIM_ROW_ID" \
          "$OWNERSHIP_LEG" "$ATTACH_VERSION" "$ATTACH_GIT_HEAD" <<'PYEOF'
import json, os, re, subprocess, sys, time, hashlib
from typing import Mapping
from datetime import datetime, timezone

repo, current, rollback = sys.argv[1], sys.argv[2].strip(), sys.argv[3].strip()
cli_staged = [t.strip() for t in sys.argv[4].split(",") if t.strip()]
apply_mode, json_mode = sys.argv[5] == "1", sys.argv[6] == "1"
install_root, census_arg, proc_root, script_dir = (
    sys.argv[7], sys.argv[8].strip(), sys.argv[9].strip() or "/proc", sys.argv[10])
lsof_fixture_arg = sys.argv[11].strip() if len(sys.argv) > 11 else ""
instance_status_arg = sys.argv[12].strip() if len(sys.argv) > 12 else ""
instance_status_cli = sys.argv[13].strip() if len(sys.argv) > 13 else ""
pid_probe_fixture_arg = sys.argv[14].strip() if len(sys.argv) > 14 else ""
evidence_dir_arg = sys.argv[15].strip() if len(sys.argv) > 15 else ""
#: THE SINGLE-TREE CLOSE PATH's target (--close <path>).  Empty means the
#: whole-class pass (unchanged behaviour).
close_path = sys.argv[16].strip() if len(sys.argv) > 16 else ""
#: THE EXECUTOR'S RECEIPT for the KV retire (--kv-receipt <token>): the
#: `repair_log` id (or the read-back) the applying lane's
#: `ens_db_repair_execute` call produced.  The executor NEVER runs the verb
#: (it is DB-free), so this is EMPTY by default — the close receipt then
#: carries `kv_receipt: null` and every kv action stays
#: `status=pending-executor` until a receipt exists.
kv_receipt = sys.argv[17].strip() if len(sys.argv) > 17 else ""
#: THE RECEIPT-ATTACH MODE's inputs (--attach-receipt <path>, v0.33.6
#: item-2a).  The claim-row key/id and the ownership leg are EXPLICIT
#: OPERATOR INPUTS — the executor cannot read another lane's partition
#: (the only cross-partition verb is ens_db_repair_execute, seat
#: maintenancer), so the resolved row id and the leg can only ever be
#: ASSERTED here, never re-derived; they are validated (shape, not truth)
#: and labelled operator-asserted in the record.  --version / --git-head
#: are optional assertions about the closed tree.
attach_receipt = sys.argv[18].strip() if len(sys.argv) > 18 else ""
claim_row_key = sys.argv[19].strip() if len(sys.argv) > 19 else ""
claim_row_id = sys.argv[20].strip() if len(sys.argv) > 20 else ""
ownership_leg_arg = sys.argv[21].strip() if len(sys.argv) > 21 else ""
attach_version = sys.argv[22].strip() if len(sys.argv) > 22 else ""
attach_git_head = sys.argv[23].strip() if len(sys.argv) > 23 else ""
#: THE SINGLE-TREE CLOSE PATH IS AN ACTION MODE: --close REMOVES a tree, so
#: the action-mode disciplines apply to it exactly as they do to --apply
#: (the ENV-derived fixture seam is refused at the shell boundary, the
#: instance-status hard refuse fires, and the S6 attestation record says it
#: was written by an action run).
if close_path:
    apply_mode = True
#: THE CLASS PREDICATE's sidecar legs (docs/runbooks/stage-tree-lifecycle.md
#: §3 (b)) — BOTH build-provenance sidecars, at their EXACT depths.  The FE
#: sidecar is FIVE levels deep: a shallow sweep misses it.
SIDECAR_BE = ("dist", "ensemble-prod.build-provenance.json")
SIDECAR_FE = ("frontend", "dist", "frontend", "browser",
              "index.html.build-provenance.json")
SIDECARS = (SIDECAR_BE, SIDECAR_FE)

#: THE SIDECAR KEY SET (runbook §4: "EXACTLY seven keys") — RECORDED in every
#: s6-attestation record as `key_set`, NEVER ENFORCED: a sidecar that drifts
#: from the seven-key set is a FINDING, not a capture failure.
SIDECAR_KEYS = ("artifact_path", "artifact_sha256", "build_at", "build_tool",
                "git_dirty", "git_head", "git_head_short")


# ── S6 PRE-APPLY ATTESTATION CAPTURE (2026-12-21, anomaly 08a7b310) ──────────
# Retention evicts `releases/<ver>` INSIDE the promote window BEFORE the
# post-promote close gate runs (r4: the v0.32.112 promote committed
# 17:43:55Z; `releases/v0.32.109` was retention-evicted 17:44:12Z — 17 s
# later), so for the just-superseded release the S6 "receipt first" source is
# ALREADY GONE and the close proceeds on the SIDECARS only.  A retire run
# that removed the tree without copying the sidecar facts destroyed them
# (r3 hit 4 trees, r4 hit 1).  These two functions are the capture: they are
# SELF-CONTAINED (module globals + args only — no closure over other script
# state) because the test extracts and execs them standalone.
def receipt_status(tag):
    """THE S6 RECEIPT PREDICATE (runbook §3 S6, executor-side).

    "RECEIPT ABSENT" INCLUDES AN UNREADABLE RECEIPT: a
    `<install_root>/releases/<tag>/manifest.json` that is MISSING, UNREADABLE,
    or carries NO `stage_provenance` block is the SAME absence — and the
    executor reads the block as ABSENT unless it is a NON-EMPTY object
    (missing key / non-object / empty object ⇒ absent — the conservative
    direction: capture rather than skip).  A falsy tag ⇒ absent (`no-tag`).
    """
    if not tag:
        return {"status": "absent", "reason": "no-tag", "path": None}
    receipt_path = os.path.join(install_root, "releases", str(tag),
                                "manifest.json")
    if not os.path.isfile(receipt_path):
        return {"status": "absent", "reason": "missing-file",
                "path": receipt_path}
    try:
        with open(receipt_path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except Exception as exc:
        return {"status": "absent",
                "reason": f"unreadable:{type(exc).__name__}",
                "path": receipt_path}
    block = doc.get("stage_provenance") if isinstance(doc, dict) else None
    if not (isinstance(block, dict) and block):
        return {"status": "absent", "reason": "no-stage-provenance-block",
                "path": receipt_path}
    return {"status": "present", "reason": None, "path": receipt_path}


def capture_s6_attestation(tree, tag, head, evidence_dir):
    """THE S6 PRE-APPLY CAPTURE — one self-contained record per tree.

    NEVER raises for a missing/unreadable sidecar (`absent` / `unreadable`
    recorded explicitly — a missing sidecar never blocks the removal); a
    WRITE/COPY failure DOES raise (the --apply caller turns it into the
    fail-closed `REFUSE(now-attestation-unwritable)` refusal).  The record is
    written atomically (`.tmp` + os.replace) to
    `<evidence-dir>/<tree-basename>/s6-attestation.json`, and BOTH sidecar
    copies land at their TREE-RELATIVE paths under the same directory.
    """
    base = os.path.basename(os.path.realpath(tree).rstrip("/"))
    out_dir = os.path.join(evidence_dir, base)
    os.makedirs(out_dir, exist_ok=True)
    sidecars = {}
    for label, rel in (("be", SIDECARS[0]), ("fe", SIDECARS[1])):
        source = os.path.join(tree, *rel)
        entry = {"status": "absent", "source": source, "copy": None,
                 "sha256": None, "fields": None,
                 "key_set": list(SIDECAR_KEYS)}
        if os.path.isfile(source):
            try:
                with open(source, "rb") as fh:
                    raw = fh.read()
            except Exception:
                entry["status"] = "unreadable"
            else:
                entry["status"] = "captured"
                entry["sha256"] = hashlib.sha256(raw).hexdigest()
                copy_path = os.path.join(out_dir, *rel)
                os.makedirs(os.path.dirname(copy_path), exist_ok=True)
                with open(copy_path, "wb") as fh:
                    fh.write(raw)
                entry["copy"] = copy_path
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except Exception as exc:
                    entry["fields_error"] = type(exc).__name__
                else:
                    if isinstance(parsed, dict):
                        entry["fields"] = parsed
                    else:
                        entry["fields_error"] = "not-an-object"
        sidecars[label] = entry
    # THE BUILD IDENTITY IS RESOLVED ONCE, HERE — from the JUST-CAPTURED
    # sidecar fields, with the SAME derivation the receipt reads.  It CANNOT
    # be resolved earlier: `be_fields` is a PRODUCT of this capture.
    be_fields = ((sidecars.get("be") or {}).get("fields") or {})
    identity = build_identity(tag, be_fields)
    attestation_path = os.path.join(out_dir, "s6-attestation.json")
    script_path = os.path.join(script_dir, "retire_stage_trees.sh")
    try:
        with open(script_path, "rb") as fh:
            script_sha = hashlib.sha256(fh.read()).hexdigest()
    except Exception:
        script_sha = None
    record = {
        "schema": "s6-attestation-v1",
        "captured_at": datetime.now(timezone.utc).isoformat().replace(
            "+00:00", "Z"),
        "apply": bool(apply_mode),
        "tree": tree,
        "tree_realpath": os.path.realpath(tree).rstrip("/"),
        "tag": tag or None,
        "head": head or None,
        "head_short": (head[:12] if head else None),
        "receipt": receipt_status(tag),
        "build_identity": identity,
        "attribution": "S2b",
        "sidecars": sidecars,
        "evidence_dir": evidence_dir,
        "attestation_path": attestation_path,
        "script": {"path": script_path, "sha256": script_sha},
    }
    tmp_path = attestation_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2)
    os.replace(tmp_path, attestation_path)
    return record


def git(*args, cwd=None, check=True):
    cmd = ["git"] + (["-C", cwd] if cwd else ["-C", repo]) + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"{cmd} failed: {r.stderr.strip()}")
    return r.stdout.strip()


# ── THE OWNERSHIP VOCABULARY IS IMPORTED, NEVER RE-DECLARED ─────────────────
# scripts/maintenance/disk_reclaim_eligibility.py is the canonical source of
# the ownership verdicts (OWNED_BY_LIVE_LANE / OWNED_BY_DEAD_LANE /
# OWNERSHIP_UNKNOWN / NOT_OWNED / NOT_APPLICABLE) and of the census readers.
# A specification authored in two places is a specification that drifts, so
# the executor imports.  A FAILED import is a FAIL-CLOSED event: nothing may
# be permissive, every non-keep tree is refused, and --apply removes nothing.
VOCAB_OK, VOCAB_ERR = True, None
try:
    sys.path.insert(0, script_dir)
    from disk_reclaim_eligibility import (  # noqa: PLC0415 - canonical vocabulary
        LSOF_COMPLETE,
        LSOF_ERROR,
        LsofScan,
        OCCUPANCY_HELD,
        OCCUPANCY_NOT_HELD,
        OCCUPANCY_UNKNOWN,
        OWNERSHIP_LIVE_LANE,
        OWNERSHIP_NOT_OWNED,
        OWNERSHIP_DEAD_LANE,
        OWNERSHIP_UNKNOWN,
        OccupancyDecision,
        TERMINAL_INSTANCE_STATUSES,
        census_read_is_complete,
        census_skipped_rows,
        claim_owner_from_row,
        collect_occupancy_scan,
        evaluate_lane_ownership,
        InstanceLiveness,
        evaluate_lsof_occupancy,
        evaluate_occupancy,
        lane_ownerships_from_kv_rows,
        merge_occupancy_legs,
        own_process_tree_pids,
        parse_lsof_fpn,
        path_is_within,
        read_process_table,
        tree_owner_uid,
        PROOF_COMPLETE,
        PROOF_ERROR,
        PROOF_VANISHED,
        PrivilegedPidProof,
        privileged_probe_command,
        probe_unreadable_pid,
        parse_pid_probe,
        unclassified_unreadable_pids,
    )
except Exception as exc:  # fail closed — refuse, never guess
    VOCAB_OK, VOCAB_ERR = False, f"{type(exc).__name__}: {exc}"


def _spacefree(text):
    """F2 (reviewer 2026-12-16): collapse any whitespace run to ONE `_`.

    The occupancy refusal is interpolated into a whitespace-DELIMITED
    receipt token, so the interpolated error must be SPACE-FREE.  VOCAB_ERR
    itself keeps its human-readable shape (``"ExcType: message"`` — the
    ownership reason reads it verbatim); only the occupancy construction
    site sanitises.
    """
    return "_".join(str(text).split())

if not VOCAB_OK:
    # ── F2 (reviewer 2026-12-16, MAJOR) — THE FAIL-CLOSED PATH MUST NOT CRASH
    # Every occupancy construction/comparison site below uses these names.
    # When the canonical import FAILED they were UNBOUND, so the very branch
    # written to handle that failure raised NameError: no named refusal, no
    # receipt, a traceback exit — the file's own contract ("a failed import
    # is a FAIL-CLOSED event … every non-keep tree is refused") was not met.
    # The stand-ins carry EXACTLY the canonical verdict strings and ONLY the
    # attributes the executor reads from a decision object (verdict, reason,
    # held_pids); they exist ONLY when the import failed, and every decision
    # they build is UNKNOWN => REFUSE.
    OCCUPANCY_HELD = "held"
    OCCUPANCY_NOT_HELD = "not-held"
    OCCUPANCY_UNKNOWN = "unknown"
    # (2026-12-28) the CLOSE path compares verdicts BY NAME (the NOT_OWNED
    # refusal, the S2-O2 leg's DEAD-LANE condition) — the stand-ins carry
    # the canonical verdict strings so a failed import still refuses with a
    # NAMED token instead of raising NameError.
    OWNERSHIP_LIVE_LANE = "OWNED_BY_LIVE_LANE"
    OWNERSHIP_DEAD_LANE = "OWNED_BY_DEAD_LANE"
    OWNERSHIP_UNKNOWN = "OWNERSHIP_UNKNOWN"
    OWNERSHIP_NOT_OWNED = "NOT_OWNED"

    class OccupancyDecision:  # noqa: N801 — stand-in for the canonical class
        """Minimal stand-in: verdict / reason / held_pids, nothing else."""

        def __init__(self, verdict, reason="", held_pids=()):
            self.verdict = verdict
            self.reason = reason
            self.held_pids = tuple(held_pids)

#: refusing ownership verdicts (only built when the vocabulary imported).
#: DEAD_LANE / NOT_OWNED / NOT_APPLICABLE are permissive BY THE CORE's own
#: definitions; the executor adds no verdict of its own.
REFUSING_OWNERSHIP = {OWNERSHIP_LIVE_LANE, OWNERSHIP_UNKNOWN} if VOCAB_OK else set()


# ── RELEASE JOURNAL — the promotion/staging authority ───────────────────────
def load_release_state(root):
    """Read the install root's release state, or name why it is absent."""
    path = os.path.join(root, "releases", "state.json")
    if not os.path.isfile(path):
        return None, f"no-release-journal:{path}"
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), None
    except Exception as exc:
        return None, f"unreadable-release-journal:{type(exc).__name__}:{exc}"


_VTAG = r"v[0-9A-Za-z][0-9A-Za-z._+-]*"
_STAGED_RE = re.compile(rf"release\s+({_VTAG})\s+staged\b")
_PROMOTED_RES = (
    re.compile(rf"promote\s+({_VTAG})\s+committed\b"),
    re.compile(rf"release\s+({_VTAG})\s+promoted\b"),
)
#: terminal SUCCESS event names only — a rollback/abort/fail never proves a
#: promotion (subset of promote_outcome.py's TERMINAL_EVENT_NAMES minus the
#: failure names; the conjunction with the detail regex keeps it safe).
_SUCCESS_EVENT_NAMES = frozenset({
    "commit", "committed", "promote", "promoted", "success", "succeeded",
    "completed", "complete", "done", "finished", "finish",
})

#: The rotated-journal directory (releases/journal-history/): the
#: `history_rotated` events move aged-out rows here, one JSON array (or a
#: {"history": [...]} object) per rotation. The promote events LIVE here
#: once rotated — a journal walk that reads only the live state.json window
#: finds no successful promote at all (measured on the real install).
_JOURNAL_ARCHIVE_DIR = "journal-history"

#: per-process cache for the archive walk: --apply re-decides every retire
#: tree with a FRESH Ctx, and re-reading ~3k archive files per pass is
#: pointless work for identical bytes.
_ARCHIVE_CACHE: dict = {}


def load_journal_fragments(root):
    """The rotated journal archives, sorted, with loud unreadable counts.

    Returns (fragments, errors): fragments is a list of
    (source_file, events) in filename order (rotation order ≈ event
    order); errors is a list of named unreadable-archive strings.
    Never raises: a missing/unreadable archive DIRECTORY is an empty
    fragment list with the error named.
    """
    archive_dir = os.path.join(root, "releases", _JOURNAL_ARCHIVE_DIR)
    cached = _ARCHIVE_CACHE.get(archive_dir)
    if cached is not None:
        return cached
    fragments, errors = [], []
    if not os.path.isdir(archive_dir):
        out = ([], [f"no-journal-archive-dir:{archive_dir}"])
        _ARCHIVE_CACHE[archive_dir] = out
        return out
    try:
        names = sorted(os.listdir(archive_dir))
    except OSError as exc:
        out = ([], [f"journal-archives-unreadable:{type(exc).__name__}"])
        _ARCHIVE_CACHE[archive_dir] = out
        return out
    for name in names:
        if not name.endswith(".json"):
            continue
        path = os.path.join(archive_dir, name)
        try:
            with open(path, encoding="utf-8") as fh:
                loaded = json.load(fh)
        except Exception as exc:  # noqa: BLE001 — one bad archive is NAMED
            errors.append(f"journal-archive-unreadable:{name}:{type(exc).__name__}")
            continue
        if isinstance(loaded, dict):
            loaded = loaded.get("history") or []
        if not isinstance(loaded, list):
            errors.append(f"journal-archive-not-a-list:{name}")
            continue
        events = [ev for ev in loaded if isinstance(ev, dict)]
        if events:
            fragments.append((path, events))
    out = (fragments, errors)
    _ARCHIVE_CACHE[archive_dir] = out
    return out


def parse_journal(state, fragments=()):
    """Walk the journal IN ORDER — the live history FIRST, then the rotated
    archives (filename order = rotation order).

    Returns (staged_tags, promoted_tags, promote_events):
      promoted_tags   — every tag a SUCCESSFUL promote event names;
      promote_events  — tag -> the event dict proving it, annotated with
                        `ts` / `detail` / `source_file` (the journal file
                        the event was read from).  Duplicates resolve
                        deterministically: latest ts wins, ties break to
                        the lexicographically FIRST source file — so the
                        RETIRE payload is stable across runs even when a
                        rotation duplicates an event.
    A `staged` event adds its tag to the staged set; a SUCCESSFUL promote
    event names a tag, records it as promoted, and REMOVES it from the
    staged set (a staged release that was successfully promoted is no
    longer staged — it is current).  A rollback, abort or failure event
    proves nothing and is ignored.
    """
    staged_seen, promoted = [], []
    promote_events: dict = {}
    fragments = [
        ("releases/state.json", [ev for ev in (state or {}).get("history") or []
                                 if isinstance(ev, dict)])
    ] + list(fragments or [])
    for source_file, events in fragments:
        for ev in events:
            if not isinstance(ev, dict):
                continue
            name = str(ev.get("event", "")).strip().lower()
            detail = str(ev.get("detail", ""))
            if name == "staged":
                m = _STAGED_RE.search(detail)
                if m:
                    staged_seen.append(m.group(1))
                continue
            if name in _SUCCESS_EVENT_NAMES:
                for rx in _PROMOTED_RES:
                    m = rx.search(detail)
                    if m:
                        tag = m.group(1)
                        promoted.append(tag)
                        if tag in staged_seen:
                            staged_seen.remove(tag)
                        prev = promote_events.get(tag)
                        ts = str(ev.get("ts", ""))
                        better = (
                            prev is None
                            or ts > str(prev.get("ts", ""))
                            or (ts == str(prev.get("ts", ""))
                                and source_file < str(prev.get("source_file", "")))
                        )
                        if better:
                            promote_events[tag] = {
                                "event": name, "detail": detail, "ts": ts,
                                "source_file": source_file,
                            }
                        break
    return staged_seen, promoted, promote_events


def superseded_staged_rows(staged_seen, promoted):
    """The STALE staged pins: rows whose tag is OLDER than a successful
    promote.  A staged row is the pin for the STAGED, NOT-YET-PROMOTED
    release; once a LATER release is promoted the row is history — it must
    not resurrect a keep role over a superseded tree (measured on the real
    install: the rotated archives carry ~70 staged rows, most of them long
    superseded)."""
    out = []
    for tag in staged_seen:
        if any(version_newer(p, tag) for p in promoted):
            out.append(tag)
    return out


def normalize_version_core(core):
    """The ONE version normalisation: a version CORE to a tuple, or None.

    A DOTTED core keeps its parts ("0.32.143" -> (0, 32, 143)).  A COMPACT
    core of exactly six digits expands to (major, minor, patch) — the
    release tooling's compact spelling of "v0.32.143" is "v032143" — so
    "032143" -> (0, 32, 143).  ANY OTHER single numeric component is
    AMBIGUOUS ("0338" is 0.3.38 OR 0.33.8; "03214" is 0.32.14 OR 0.3.214)
    and is therefore INCOMPARABLE (None): an incomparable version NEVER
    compares as newer, and a tree whose version cannot be parsed is
    refused, never retired.
    """
    parts = core.split(".")
    if len(parts) == 1:
        digits = parts[0]
        if len(digits) != 6 or not digits.isdigit():
            return None
        return (int(digits[0]), int(digits[1:3]), int(digits[3:6]))
    if not all(part.isdigit() for part in parts):
        return None
    return tuple(int(part) for part in parts)


def parse_version(tag):
    """Dotted-numeric version tuple, or None when the tag is incomparable."""
    if not tag or not tag.startswith("v"):
        return None
    core = tag[1:].split("-", 1)[0].split("+", 1)[0]
    return normalize_version_core(core)


def version_newer(a, b):
    """True when version(a) > version(b); None when incomparable (fail closed)."""
    va, vb = parse_version(a), parse_version(b)
    if va is None or vb is None:
        return None
    n = max(len(va), len(vb))
    va, vb = va + (0,) * (n - len(va)), vb + (0,) * (n - len(vb))
    return va > vb


def successor_gate(tag, state_present, promoted, promote_events=None):
    """THE SUCCESSOR-PROMOTED PROOF.

    A tree may be retired only when the journal PROVES a successful promote
    of a release NEWER than the tree's tag.  Returns
    (proven, refusal_reason, proof) — proof is the payload dict naming the
    proving promote event (successor tag, event name, ts, journal detail,
    source file) or None.
    """
    if not state_present:
        return False, "successor-unproven(no-release-journal)", None
    if parse_version(tag) is None:
        return False, (
            f"successor-unproven(tag-not-version-comparable:{tag or 'untagged'})"
        ), None
    newer = [p for p in promoted if version_newer(p, tag)]
    if newer:
        newest = newer[0]
        for p in newer[1:]:
            if version_newer(p, newest):
                newest = p
        event = (promote_events or {}).get(newest)
        return True, None, {"successor": newest, "event": event}
    if not promoted:
        return False, "successor-unproven(no-successful-promotion-in-journal)", None
    return False, f"successor-unproven(no-promoted-release-newer-than:{tag or 'untagged'})", None


#: THE HOUSE HOLD MARKERS — the marker directory (relative to the canonical
#: repo), the STRUCTURED marker line, and the reason token.  A marker is an
#: EXPLICIT, non-documentation file (not ``README*``, not ``*.md``) whose
#: structured line is ``path: <absolute path>`` (``path=<abs>``; a leading
#: ``held `` is accepted).  A bare path in PROSE is not a hold.
#:
#: THE PATTERN IS COPIED, NOT IMPORTED: the house reference implementation is
#: scripts/maintenance/disk_class_tmp_unattended.py and the modules of one
#: commission are file-disjoint by contract — a shared import would couple
#: two files that must merge separately.
_HOLD_DIR_RELATIVE = (".agents", "shared", "maintenance", "holds")
_HELD_LINE_RE = re.compile(r"^\s*(?:held\s+)?path\s*[:=]\s*(\S+)\s*$")
REASON_HELD_BY_NAME = "held-by-name"


def read_hold_markers(repo_path):
    """(held_paths, marker_files) — the paths the house hold markers name.

    An ABSENT directory means ZERO holds (not an error).  A marker that
    cannot be read asserts nothing; a marker that names no absolute path
    asserts nothing; a README/``.md`` file is documentation, never a marker.
    Both the literal path and its realpath-normalised form are held, so a
    symlinked tree still matches.
    """
    held, files = set(), []
    directory = os.path.join(repo_path, *_HOLD_DIR_RELATIVE)
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return held, files
    for name in names:
        path = os.path.join(directory, name)
        base = os.path.basename(path).lower()
        if base.startswith("readme") or base.endswith(".md"):
            continue  # documentation, never a marker
        try:
            if not os.path.isfile(path):
                continue
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                content = handle.read()
        except OSError:
            continue
        files.append(path)
        for line in content.splitlines():
            match = _HELD_LINE_RE.match(line)
            if not match:
                continue
            value = match.group(1).strip()
            if not value.startswith("/"):
                continue
            held.add(value)
            held.add(os.path.realpath(value))
    return held, files


def read_census(census_path):
    """Load the `wt.active.*` / `wt.claim.*` census rows (JSON object).

    N2 (2026-12-15): the census input is a JSON OBJECT of the form
    {"scope": "whole-table", "rows": {<kv rows>}}.  A bare {<kv rows>}
    object (no scope key) is a PARTITIONED read — shared_meta_kv returns
    ONE partition, so a bare object cannot prove it covers every lane; it
    is refused (census_scope_partition).  The scope marker must be the
    literal "whole-table".

    Optionally reads top-level `context_keys` (meta_key -> context_key),
    `ambiguous_keys` (list) and `read_at`, and attaches `_context_key` /
    `_context_key_ambiguous` to each row.  Returns (rows, err, meta).
    A legacy census (no context_keys) yields no enrichment and reproduces
    the previous behaviour.
    """
    if not census_path:
        return None, "no-census-source", {}
    try:
        with open(census_path, encoding="utf-8") as fh:
            raw = fh.read()
        loaded = json.loads(raw)
    except Exception as exc:
        return None, f"census-unreadable:{type(exc).__name__}", {}
    if not isinstance(loaded, dict):
        return None, "census-not-a-json-object", {}
    # N2: a legacy bare object (no scope key) is a partitioned read.
    if "scope" not in loaded or "rows" not in loaded:
        return None, "census_scope_partition(scope marker missing -> the input is a single-partition read)", {}
    if loaded.get("scope") != "whole-table":
        return None, f"census_scope_partition(scope={loaded.get('scope')!r} is not whole-table)", {}
    rows = loaded.get("rows")
    if not isinstance(rows, dict):
        return None, "census_scope_partition(rows must be a JSON object)", {}
    sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    context_keys = loaded.get("context_keys")
    if not isinstance(context_keys, dict):
        context_keys = {}
    ambiguous_keys = loaded.get("ambiguous_keys")
    if not isinstance(ambiguous_keys, list):
        ambiguous_keys = []
    read_at = loaded.get("read_at")
    if not (isinstance(read_at, str) and read_at.strip()):
        try:
            mtime = os.path.getmtime(census_path)
            read_at = datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()
        except Exception:
            read_at = None
    enriched = {}
    for k, v in rows.items():
        if isinstance(v, dict):
            row = dict(v)
            if k in ambiguous_keys:
                row["_context_key_ambiguous"] = True
            else:
                ck = context_keys.get(k)
                if isinstance(ck, str) and ck.strip() != "":
                    row["_context_key"] = ck
            enriched[k] = row
        else:
            enriched[k] = v
    meta = {
        "sha256": sha,
        "read_at": read_at,
        "context_keys": context_keys,
        "ambiguous_keys": ambiguous_keys,
        "context_keys_count": len(context_keys),
    }
    return enriched, None, meta


def read_instance_status(path):
    """Read owner-instance liveness input (pure-ish file read)."""
    if not path:
        return None, {"source": None, "sha256": None, "read_at": None, "count": 0}, None
    try:
        with open(path, encoding="utf-8") as fh:
            raw = fh.read()
        loaded = json.loads(raw)
    except Exception as exc:
        info = {"source": path, "sha256": None, "read_at": None, "count": 0,
                "error": f"instance-status-unreadable:{type(exc).__name__}"}
        # include exc detail? keep type only per spec-ish
        return None, info, info["error"]
    if not isinstance(loaded, dict):
        info = {"source": path, "sha256": None, "read_at": None, "count": 0,
                "error": "instance-status-not-a-json-object"}
        return None, info, info["error"]
    sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    # read_at
    if isinstance(loaded.get("read_at"), str) and loaded.get("read_at").strip():
        read_at = loaded.get("read_at").strip()
    else:
        try:
            read_at = datetime.fromtimestamp(os.path.getmtime(path), tz=timezone.utc).isoformat()
        except Exception:
            read_at = None
    if not VOCAB_OK:
        info = {"source": path, "sha256": sha, "read_at": read_at, "count": 0,
                "error": "instance-status-unavailable:vocabulary-import-failed"}
        return None, info, info["error"]
    il = InstanceLiveness.from_mapping(loaded, read_at=read_at,
                                     source=loaded.get("source") if isinstance(loaded.get("source"), str) else "instance_status")
    if il is None:
        # empty statuses or unparseable
        # determine if empty statuses
        statuses_raw = loaded.get("statuses") if isinstance(loaded.get("statuses"), dict) else loaded
        if not statuses_raw:
            err = "instance-status-empty-read"
        else:
            err = "instance-status-empty-read"
        info = {"source": path, "sha256": sha, "read_at": read_at, "count": 0,
                "error": err}
        return None, info, err
    info = {"source": path, "sha256": sha, "read_at": il.read_at, "count": len(il.statuses)}
    return il, info, None


def scan_proc(root, exclude):
    """ONE process-census scan per decision pass (the core's reader)."""
    if not VOCAB_OK:
        return None, None, "proc-census-unavailable(ownership-vocabulary-import-failed)"
    try:
        entries = [e for e in os.listdir(root) if e.isdigit()]
    except OSError as exc:
        return None, None, f"proc-census-unreadable:{type(exc).__name__}"
    present = len(entries) - sum(1 for e in entries if int(e) in exclude)
    table = read_process_table(root, exclude_pids=exclude)
    err = None
    return table, present, err


class Ctx:
    """One decision pass's inputs: roles, journal, both censuses."""

    def __init__(self):
        state, state_err = load_release_state(install_root)
        self.state, self.state_err = state, state_err
        self.fragments, self.archive_errors = load_journal_fragments(install_root)
        self.staged_journal, self.promoted, self.promote_events = parse_journal(
            state, self.fragments)
        # a `staged` row superseded by a LATER successful promote is STALE —
        # it no longer grants the staged-release keep role (the successor
        # proof outranks the pin); the tag stays in staged_set so the (D)
        # void record can still fire, and the staleness is visible as
        # staged_journal minus staged.
        self.stale_staged = superseded_staged_rows(self.staged_journal, self.promoted)
        self.staged_set = set(self.staged_journal) | set(cli_staged)
        # the EFFECTIVE staged set — what actually pins a tree now (the
        # stale rows stay in staged_set only so the (D) void record can
        # still fire on them)
        self.staged_effective = self.staged_set - set(self.stale_staged)
        if cli_staged and self.staged_journal:
            self.staged_source = "cli+journal"
        elif cli_staged:
            self.staged_source = "cli"
        elif self.staged_journal:
            self.staged_source = "journal"
        else:
            self.staged_source = "none"
        self.instance_liveness, self.instance_status_info, self.instance_status_err = read_instance_status(instance_status_arg)
        # THE HOUSE HOLD MARKERS — a marker that names a tree KEEPS it.  The
        # marker directory lives under the canonical repo; an absent directory
        # means ZERO holds (not an error).
        self.held_paths, self.hold_markers = read_hold_markers(repo)
        # apply-mode hard refuse for explicitly passed but unreadable
        # (the SINGLE-TREE CLOSE path is an ACTION path too: it removes).
        if ((apply_mode or close_path) and instance_status_arg
                and self.instance_status_err):
            print("REFUSE(instance-status-unreadable-in-apply-mode): " + self.instance_status_err, file=sys.stderr)
            sys.exit(78)
        self.census_rows, self.census_err, self.census_meta = read_census(census_arg)
        self.census_skipped = 0
        self.census_scope = "whole-table" if (self.census_err is None
                                             and self.census_rows is not None) else None
        self.census_context_keys_count = (self.census_meta or {}).get("context_keys_count", 0)
        self.census_ambiguous_keys = (self.census_meta or {}).get("ambiguous_keys", [])
        self.census_sha256 = (self.census_meta or {}).get("sha256")
        self.census_read_at = (self.census_meta or {}).get("read_at")
        if VOCAB_OK and self.census_rows is not None:
            self.ownerships = lane_ownerships_from_kv_rows(
                self.census_rows, instance_liveness=self.instance_liveness)
            # W4: completeness is ALL-ROWS-PARSED, not "non-empty".  A
            # garbage/truncated row cannot be evaluated and may BE the claim
            # that owns the candidate — a non-empty unparseable census is an
            # INCOMPLETE read (OWNERSHIP_UNKNOWN(census_read_incomplete) ⇒
            # REFUSE), never permissive.
            self.census_skipped = census_skipped_rows(self.census_rows)
            self.census_complete = census_read_is_complete(self.census_rows)
        else:
            self.ownerships, self.census_complete = (), False
        exclude = {os.getpid()}
        self.proc_table, self.proc_present, self.proc_err = scan_proc(proc_root, exclude)
        if self.proc_table is not None:
            self.proc_complete = self.proc_table.complete
            self.proc_inspected = len(self.proc_table.rows)
            self.proc_unreadable = sorted(
                set(self.proc_table.unreadable_cwd_pids)
                | set(self.proc_table.unreadable_cmdline_pids))
        else:
            self.proc_complete, self.proc_inspected, self.proc_unreadable = False, 0, []
        # THE PROC-CENSUS STATE (D7 leg a): unavailable (nothing was read —
        # fail closed) / partial (the scan ran, some entries blind — LOUD
        # UNKNOWN, never a refusal) / complete.
        if self.proc_err or self.proc_table is None:
            self.proc_state = "unavailable"
        elif not self.proc_complete:
            self.proc_state = "partial"
        else:
            self.proc_state = "complete"
        # ── THE UID-SCOPED OCCUPANCY SCAN — one /proc read per OWNER UID,
        # per decision pass (every tree of the same owner shares it).  Built
        # LAZILY: a pass that never asks for an occupancy verdict never pays
        # for the scan.
        self._occupancy_scans: dict = {}
        self._pid_proofs: dict = {}
        self._pid_proofs_elapsed_ms: dict = {}
        self._pid_probe_cleared: dict = {}
        self._pid_probe_held: dict = {}
        self._pid_probe_error: dict = {}
        self._pid_probe_vanished: dict = {}
        # ── THE PRIVILEGED LSOF CAPTURE (FACT 3) — ONE cached capture per
        # decision pass, built LAZILY like the /proc scans above.  The cached
        # value is `(participates, scan_or_none)`: participates=False means
        # the leg did NOT run (a test seam) and the fallback decides alone.
        self._lsof_capture = None
        self.lsof_elapsed_ms = None
        #: the exclusion set for the lsof leg — the scanner's OWN process
        #: tree, TRANSITIVE (the capture spawns sudo/lsof descendants).
        self._lsof_excluded: tuple = ()

    def occupancy_scan(self, owner_uid):
        """The uid-scoped /proc scan for ONE owner uid (cached per pass).

        The scan is scoped to the tree OWNER's uid: OTHER-UID PROCESSES ARE
        OUT OF SCOPE BY CONSTRUCTION — they cannot hold a nea-owned
        checkout, so they are not scanned and never become a blind spot.
        """
        scan = self._occupancy_scans.get(owner_uid)
        if scan is None:
            scan = collect_occupancy_scan(
                proc_root,
                exclude_pids={os.getpid()},
                uids={owner_uid},
            )
            self._occupancy_scans[owner_uid] = scan
        return scan

    def occupancy(self, real_path):
        """THE UID-SCOPED OCCUPANCY LEG — the verdict for ONE tree.

        SCOPE: the tree OWNER's uid.  OTHER-UID PROCESSES ARE OUT OF SCOPE
        BY CONSTRUCTION (a process running as another uid cannot hold a
        nea-owned checkout).

        FAIL CLOSED: an UNREADABLE leg, an undeterminable uid and an
        unreadable owner are all UNKNOWN — and UNKNOWN refuses.  The tree is
        never removed behind an incomplete scan.
        """
        if not VOCAB_OK:
            return OccupancyDecision(
                verdict=OCCUPANCY_UNKNOWN,
                # F2: the token lands in a whitespace-delimited receipt
                # (stdout `reasons=`, the --apply REFUSE receipt), so the
                # interpolated import error is sanitised SPACE-FREE here —
                # VOCAB_ERR itself keeps its spaced shape (the ownership
                # reason at ownership_reason() reads it verbatim).
                reason=f"occupancy-vocabulary-import-failed:{_spacefree(VOCAB_ERR)}",
            )
        owner_uid, owner_error = tree_owner_uid(real_path)
        if owner_uid is None:
            # The tree's OWNER could not be read: the SCOPE is unknown, so
            # the scan cannot be scoped at all.  Fail closed.  (M12, 2026-
            # 12-17: the reason carries the LEG PREFIX — `proc:` — exactly
            # like the core's identical failure in evaluate_occupancy
            # (disk_reclaim_eligibility.py: `proc:{owner_uid_error or ...}`),
            # so every verdict line names its leg.  `tree_owner_uid`'s error
            # shapes (`owner-uid-unreadable:<ExcName>`,
            # `owner-uid:tree-path-unparseable`) and the fallback are
            # space-free, so the prefixed token stays receipt-safe.)
            return OccupancyDecision(
                verdict=OCCUPANCY_UNKNOWN,
                reason=f"proc:{owner_error or 'owner-uid-unknown'}",
            )
        scan = self.occupancy_scan(owner_uid)
        proofs = self.pid_proofs(scan, owner_uid)
        dec = evaluate_occupancy(
            scan, real_path, owner_uid=owner_uid, owner_uid_error=owner_error,
            privileged_proofs=proofs)
        # EXACT per-pass proof accounting for telemetry (never per-tree sums):
        # the cached proofs dict is the source of truth for probed/error/
        # vanished; a COMPLETE proof whose pid this decision HELD is held,
        # ACCUMULATED IN A SET per owner uid exactly like cleared (N1: the
        # last tree's decision must not wipe an earlier tree's held pids —
        # the set is order-independent across the pass's decisions); the
        # not-in-cleared guard is the CURRENT decision's cleared pids (a
        # decision never holds and clears the same pid), never the
        # accumulated set (an earlier tree's clear must not erase a later
        # tree's hold); cleared pids accumulate in a SET per owner uid.
        proofs_map = self._pid_proofs.get(owner_uid, {})
        if owner_uid not in self._pid_probe_cleared:
            self._pid_probe_cleared[owner_uid] = set()
        self._pid_probe_cleared[owner_uid].update(dec.cleared_pids)
        if owner_uid not in self._pid_probe_held:
            self._pid_probe_held[owner_uid] = set()
        self._pid_probe_held[owner_uid].update(
            pid for pid, pr in proofs_map.items()
            if pr.state == PROOF_COMPLETE
            and pid in set(dec.held_pids)
            and pid not in set(dec.cleared_pids))
        self._pid_probe_error[owner_uid] = sum(
            1 for pr in proofs_map.values() if pr.state == PROOF_ERROR)
        self._pid_probe_vanished[owner_uid] = sum(
            1 for pr in proofs_map.values() if pr.state == PROOF_VANISHED)
        return dec

    # ── THE PRIVILEGED LSOF LEG (FACT 3) — the completeness lever ──────────
    # ONE cached capture per decision pass (like the /proc scans above);
    # NEVER per candidate.  The two captures are the measured pair:
    #   * cwd dimension:         `sudo -n lsof -a -d cwd -Fpn`   (~0.2 s)
    #   * open-files dimension:  ONE GLOBAL `sudo -n lsof -Fpn` (~0.9 s)
    # `+D <dir>` IS FORBIDDEN — it re-walks the directory tree per process
    # and TIMED OUT at 90 s on this host; the global capture is parsed in
    # Python (parse_lsof_fpn) and filtered against the tree instead.
    _LSOF_SUDO_TIMEOUT_S = 120  # bounded; the measured cost is ~1.2 s total

    def _lsof_run(self, *args, sudo_options=()):
        """Run ONE bounded `sudo -n [sudo_options] -- <command...>` capture.

        Returns ``(stdout, stderr, returncode, timed_out)``.  The timeout is
        a subprocess kill, not an rc=124 — both are classified the same way
        (an ERROR capture) by parse_lsof_fpn.

        A SPAWN FAILURE NEVER RAISES (M12 residual a, 2026-12-17): a missing
        or unexecutable `sudo` (`FileNotFoundError` — covered by `OSError`,
        as are permission/exec-format failures) is caught here and returned
        as an ERROR capture — ``(stdout="", stderr="spawn-failed:<ExcName>",
        returncode=127, timed_out=False)``.  rc=127 with stderr classifies
        as ERROR everywhere the capture flows: the probe reads `rc != 0`
        (`lsof-refused:rc=127:spawn-failed:<ExcName>`) and parse_lsof_fpn
        reads `rc >= 2` (`lsof-rc=127:stderr=...`) — either way the leg's
        census is ERROR => the merged verdict is UNKNOWN => REFUSE.  A box
        without sudo degrades to the fail-closed refusal, never a crash out
        of the scan.

        THE ``--`` IS LOAD-BEARING: ``sudo -n lsof -a -d cwd -Fpn`` makes
        sudo parse ``-a``/``-d`` as ITS OWN options and print its usage
        (measured: rc=1, usage on stderr).  ``sudo -n -- lsof ...`` passes
        every following argument to the COMMAND verbatim.  SUDO's own
        options (the probe's ``-l``) go BEFORE the ``--``; the command's
        arguments go after it (``sudo -n -- -l lsof`` would run a command
        named ``-l``).
        """
        try:
            r = subprocess.run(
                ["sudo", "-n", *sudo_options, "--", *args],
                capture_output=True, text=True,
                timeout=self._LSOF_SUDO_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return "", "", None, True
        except OSError as exc:  # FileNotFoundError is an OSError subclass
            return "", f"spawn-failed:{type(exc).__name__}", 127, False
        return r.stdout, r.stderr, r.returncode, False

    def _lsof_from_sudo(self):
        """The REAL privileged capture: probe, then the two measured legs.

        The `sudo -n -l lsof` probe is the authorization check (one cheap
        subprocess per pass): a refused probe is `lsof-refused:rc=N` — the
        leg is unavailable, and its ERROR capture means the merged census is
        UNKNOWN (fail closed); the /proc leg's HOLDERS are still named (HELD
        outranks UNKNOWN in the merge).
        """
        out, err, rc, _timed_out = self._lsof_run("lsof", sudo_options=("-l",))
        if rc != 0:
            return LsofScan(
                state=LSOF_ERROR,
                error=f"lsof-refused:rc={rc}:{'_'.join(err.split())[:80]}",
            )
        cwd_paths: dict = {}
        open_paths: dict = {}
        pids_seen = 0
        for args, dimension in (
            (("-a", "-d", "cwd", "-Fpn"), "cwd"),
            (("-Fpn",), "open"),
        ):
            out, err, rc, timed_out = self._lsof_run("lsof", *args)
            state, error, names = parse_lsof_fpn(
                out, err, rc, timeout=timed_out)
            if state != LSOF_COMPLETE:
                # THE RC=1 GOTCHA decided by the core: rc=1 with EMPTY
                # stderr is COMPLETE (no open files); rc=1 WITH stderr
                # (e.g. `lsof: WARNING: can't stat(...)`) is an ERROR — a
                # partial result is never a clearance.
                return LsofScan(state=state, error=error)
            pids_seen = max(pids_seen, len(names))
            if dimension == "cwd":
                for pid, targets in names.items():
                    cwd_paths[pid] = targets[0] if targets else ""
            else:
                for pid, targets in names.items():
                    open_paths[pid] = tuple(targets)
        return LsofScan(
            state=LSOF_COMPLETE,
            cwd_paths=cwd_paths,
            open_paths=open_paths,
            pids_seen=pids_seen,
            error=None,
            source="sudo",
        )

    def _lsof_from_fixture(self):
        """A synthetic capture (TEST SEAM ONLY — `--lsof-fixture <file>`).

        JSON shape: {"state": "complete"|"error", "error": null|"reason",
                     "cwd": {"<pid>": "<path>"},
                     "open": {"<pid>": ["<path>", ...]}}
        ANY malformation is an ERROR capture (fail closed) — a broken fixture
        must never read as a clearance.
        """
        try:
            with open(lsof_fixture_arg, encoding="utf-8") as fh:
                payload = json.load(fh)
        except (OSError, ValueError) as exc:
            return LsofScan(state=LSOF_ERROR,
                            error=f"lsof-fixture-unreadable:{type(exc).__name__}")
        if not isinstance(payload, dict) or "state" not in payload:
            return LsofScan(state=LSOF_ERROR, error="lsof-fixture-invalid")
        state = payload.get("state")
        if state not in (LSOF_COMPLETE, LSOF_ERROR):
            return LsofScan(state=LSOF_ERROR, error="lsof-fixture-invalid")
        if state == LSOF_ERROR:
            return LsofScan(state=state, error=str(payload.get("error") or "fixture-error"),
                            source="fixture")
        cwd_paths: dict = {}
        open_paths: dict = {}
        for key, sink, multi in (("cwd", cwd_paths, False), ("open", open_paths, True)):
            block = payload.get(key) or {}
            if not isinstance(block, dict):
                return LsofScan(state=LSOF_ERROR, error="lsof-fixture-invalid")
            for pid_text, value in block.items():
                try:
                    pid = int(pid_text)
                except (TypeError, ValueError):
                    return LsofScan(state=LSOF_ERROR, error="lsof-fixture-invalid")
                if multi:
                    if not isinstance(value, list) or \
                            not all(isinstance(p, str) for p in value):
                        return LsofScan(state=LSOF_ERROR, error="lsof-fixture-invalid")
                    sink[pid] = tuple(value)
                else:
                    if not isinstance(value, str):
                        return LsofScan(state=LSOF_ERROR, error="lsof-fixture-invalid")
                    sink[pid] = value
        return LsofScan(
            state=LSOF_COMPLETE,
            cwd_paths=cwd_paths,
            open_paths=open_paths,
            pids_seen=len(set(cwd_paths) | set(open_paths)),
            error=None,
            source="fixture",
        )

    def pid_proofs(self, scan, owner_uid):
        cached = self._pid_proofs.get(owner_uid)
        if cached is not None:
            return cached
        started = time.monotonic()
        # (a) vocabulary import failed ⇒ abstain
        if not VOCAB_OK:
            self._pid_proofs[owner_uid] = {}
            self._pid_proofs_elapsed_ms[owner_uid] = int((time.monotonic() - started) * 1000)
            return {}
        pids = unclassified_unreadable_pids(scan, owner_uid)
        if not pids:
            self._pid_proofs[owner_uid] = {}
            self._pid_proofs_elapsed_ms[owner_uid] = int((time.monotonic() - started) * 1000)
            return {}
        # (c) proc_root != /proc ⇒ abstain
        if proc_root != "/proc" and not pid_probe_fixture_arg:
            self._pid_proofs[owner_uid] = {}
            self._pid_proofs_elapsed_ms[owner_uid] = int((time.monotonic() - started) * 1000)
            return {}
        # (b) fixture given
        if pid_probe_fixture_arg:
            payload = None
            file_err = None
            try:
                with open(pid_probe_fixture_arg, encoding="utf-8") as fh:
                    payload = json.load(fh)
            except (OSError, ValueError) as exc:
                file_err = f"pid-probe-fixture-unreadable:{type(exc).__name__}"
            proofs = {}
            if file_err is not None:
                for pid in pids:
                    proofs[pid] = PrivilegedPidProof(
                        pid=pid, state=PROOF_ERROR, source="fixture",
                        error=file_err)
            else:
                if not isinstance(payload, Mapping):
                    payload = None
                for pid in pids:
                    if payload is None:
                        proofs[pid] = PrivilegedPidProof(
                            pid=pid, state=PROOF_ERROR, source="fixture",
                            error="pid-probe-fixture-invalid")
                    else:
                        proofs[pid] = parse_pid_probe(payload, pid, source="fixture")
            self._pid_proofs[owner_uid] = proofs
            self._pid_proofs_elapsed_ms[owner_uid] = int((time.monotonic() - started) * 1000)
            return proofs
        # (d) real sudo probe
        proofs = {}
        for pid in pids:
            argv = privileged_probe_command(pid)
            try:
                r = subprocess.run(list(argv), capture_output=True, text=True, timeout=60)
                stdout, stderr, rc, timed_out = r.stdout, r.stderr, r.returncode, False
            except subprocess.TimeoutExpired:
                stdout, stderr, rc, timed_out = None, None, None, True
            except OSError:
                stdout, stderr, rc, timed_out = None, None, None, False
            proofs[pid] = probe_unreadable_pid(
                pid, run_capture=lambda a, s=stdout, e=stderr, c=rc, t=timed_out: (s, e, c, t),
                proc_root=proc_root, source="sudo-lsof-p")
        self._pid_proofs[owner_uid] = proofs
        self._pid_proofs_elapsed_ms[owner_uid] = int((time.monotonic() - started) * 1000)
        return proofs

    def lsof_capture(self):
        """THE LSOF CAPTURE, cached per decision pass.

        Participation rules (in order):
          * the canonical vocabulary FAILED to import — the leg cannot build
            decisions at all: abstain (the census is the occupancy leg's
            UNKNOWN, fail closed);
          * `--lsof-fixture <file>` (TEST SEAM) — the synthetic capture;
          * `--proc-root <root> != /proc` (TEST SEAM) — the privileged
            capture reads the REAL host, not the fixture proc root, so it
            CANNOT be driven under the seam: abstain, LOUDLY, and the
            uid-scoped fallback decides alone (a seam run is never a prod
            receipt);
          * otherwise the REAL capture (probe + two measured sudo lsof legs).

        PROVENANCE (M12 residual b, 2026-12-17): the fixture value this
        module receives is PROVENANCE-SCREENED at the shell boundary — the
        ENV-derived `ENSEMBLE_LSOF_FIXTURE` is honoured only OUTSIDE apply
        mode; an apply-mode run with the env var set is HARD-REFUSED there
        (`lsof-fixture-env-in-apply-mode`, rc=78) before this python starts.
        The explicit `--lsof-fixture` ARG may still drive the seam here (the
        dry-run tests); it never arrives in a real apply run on its own.
        """
        if self._lsof_capture is not None:
            return self._lsof_capture
        started = time.monotonic()
        if not VOCAB_OK:
            capture = (False, None)
        elif lsof_fixture_arg:
            capture = (True, self._lsof_from_fixture())
        elif proc_root != "/proc":
            capture = (False, None)
        else:
            capture = (True, self._lsof_from_sudo())
        if capture[0]:
            self._lsof_excluded = own_process_tree_pids(proc_root, os.getpid())
        else:
            self._lsof_excluded = ()
        self.lsof_elapsed_ms = int((time.monotonic() - started) * 1000)
        self._lsof_capture = capture
        return capture

    def lsof_occupancy(self, real_path):
        """The LSOF leg's verdict for ONE tree — None when it abstains."""
        participates, scan = self.lsof_capture()
        if not participates:
            return None
        return evaluate_lsof_occupancy(
            scan, real_path, exclude_pids=self._lsof_excluded)

    def occupancy_merged(self, real_path):
        """THE CENSUS VERDICT for ONE tree — the STRICT merge of both legs.

        PRIMARY = the privileged lsof leg (ALL uids — cwd + open files);
        FALLBACK = the uid-scoped /proc leg (the owner-uid authority).  The
        merge is STRICT (core merge_occupancy_legs): HELD if either leg
        finds a holder; UNKNOWN if either leg is unknown; NOT_HELD only when
        BOTH legs are COMPLETE and holder-free.  A failed vocabulary import
        cannot merge at all — the census is exactly the occupancy leg's
        UNKNOWN (fail closed).
        """
        proc_decision = self.occupancy(real_path)
        if not VOCAB_OK:
            return proc_decision
        return merge_occupancy_legs(self.lsof_occupancy(real_path), proc_decision)

    def lsof_telemetry(self):
        """THE LSOF LEG's telemetry — STDERR ONLY (volatile numbers).

        Carries BOTH legs' story: the lsof capture's state, the pid/name
        counts, its measured per-pass cost, and the abstention reason when
        the leg did not run (a test seam).
        """
        if self._lsof_capture is None:
            return "state=not-run"
        participates, scan = self._lsof_capture
        if not participates:
            # Participation is refused in exactly two shapes (see
            # lsof_capture): a failed canonical import, or the --proc-root
            # TEST SEAM (the privileged capture cannot drive a fixture proc
            # root).  The `--lsof-fixture` seam wins over the proc seam, so
            # a fixture run never lands in this branch.
            reason = ("vocabulary-import-failed" if not VOCAB_OK
                      else "proc-root-test-seam")
            return f"state=abstained(reason={reason})"
        if scan is None or scan.state != LSOF_COMPLETE:
            error = scan.error if scan is not None else "no-capture"
            return f"state=error(source={scan.source if scan else '-'};" \
                   f"error={'_'.join(str(error).split()) or 'unknown'})"
        open_names = sum(len(v) for v in scan.open_paths.values())
        return (f"state=complete(source={scan.source};pids={scan.pids_seen};"
                f"cwd-names={len(scan.cwd_paths)};open-names={open_names};"
                f"excluded={len(self._lsof_excluded)};"
                f"elapsed_ms={self.lsof_elapsed_ms})")

    def pid_probe_telemetry(self, scan=None, owner_uid=None):
        """ONE new STDERR line per pass for the pid-proof leg.

        If no scan/owner_uid given, pick the first cached occupancy scan.
        """
        if scan is None:
            if self._occupancy_scans:
                uid0 = sorted(self._occupancy_scans)[0]
                scan = self._occupancy_scans[uid0]
                owner_uid = uid0
            else:
                scan = None
                owner_uid = None
        if owner_uid is None:
            # no scan ran ⇒ not-needed
            return "state=not-needed"
        if not VOCAB_OK:
            return "state=abstained(reason=vocabulary-import-failed)"
        try:
            ps = unclassified_unreadable_pids(scan, owner_uid)
        except Exception:
            ps = ()
        if not ps:
            return "state=not-needed"
        if proc_root != "/proc" and not pid_probe_fixture_arg:
            return "state=abstained(reason=proc-root-test-seam)"
        source = "fixture" if pid_probe_fixture_arg else "sudo"
        proofs = self._pid_proofs.get(owner_uid, {})
        probed = len(proofs)
        cleared_n = len(self._pid_probe_cleared.get(owner_uid) or ())
        held_n = len(self._pid_probe_held.get(owner_uid) or ())
        error_n = self._pid_probe_error.get(owner_uid, 0)
        vanished_n = self._pid_probe_vanished.get(owner_uid, 0)
        # if proofs empty but pids non-empty due to abstain? handled.
        elapsed = self._pid_proofs_elapsed_ms.get(owner_uid, 0)
        return (f"state=complete(source={source};probed={probed};cleared={cleared_n};"
                f"held={held_n};error={error_n};vanished={vanished_n};"
                f"elapsed_ms={elapsed})")

    def held_pids(self, real_path):
        """Live pids whose cwd is under the tree; None when unknowable.

        An UNREADABLE /proc/<pid>/cwd is UNKNOWN-HELD, never unheld — it is
        carried by the completeness gate and named via the unreadable count;
        a process you cannot inspect may hold the tree.
        """
        if self.proc_table is None:
            return None
        out = []
        for row in self.proc_table.rows:
            if row.cwd and path_is_within(os.path.realpath(row.cwd), real_path):
                out.append(row.pid)
        return sorted(out)

    def is_held_by_name(self, real_path):
        """True when a HOUSE HOLD MARKER names this tree (exact path).

        The marker is an EXPLICIT operator assertion: the tree is held and is
        never proposed for retirement, whatever its hygiene says.  The
        marker directory lives under the canonical repo; an absent directory
        means ZERO holds (not an error).
        """
        return bool(self.held_paths) and real_path in self.held_paths

    def proc_unavailable_reason(self):
        """The named refusal for an UNAVAILABLE proc census (nothing read).

        Fail closed: zero evidence is not "no holders".  A PARTIAL census
        (some entries blind) is NOT a refusal — it degrades LOUDLY to
        held=unknown(census-partial) on the record (D7 leg a) — but a census
        that could not be read AT ALL still refuses.
        """
        return f"held=unknown(proc-census-unavailable:{self.proc_err})"

    def occupancy_telemetry(self):
        """The occupancy leg's VOLATILE counters — STDERR ONLY (D7 leg d).

        stdout carries the STABLE classification tokens (``occupancy=``);
        the counters (how many pids were scanned, how many legs were gone
        mid-scan) move, so they never reach stdout.
        """
        if not self._occupancy_scans:
            return "state=not-scanned"
        parts = []
        for uid in sorted(self._occupancy_scans):
            scan = self._occupancy_scans[uid]
            vanished = sum(row.vanished for row in scan.rows)
            parts.append(f"uid={uid}:scanned={len(scan.rows)};"
                         f"excluded={len(scan.excluded_pids)};"
                         f"vanished={vanished + len(scan.vanished_pids)}")
        return ";".join(parts)

    def ownership_decision(self, path):
        """THE CANONICAL OWNERSHIP VERDICT for a path (None when the
        canonical vocabulary could not be imported).

        ONE evaluation per call site: the refusal reason, the S2-O3
        CREATOR-GONE leg and the candidate's displayed verdict all read the
        SAME decision — a second evaluation could disagree with the first.
        """
        if not VOCAB_OK:
            return None
        return evaluate_lane_ownership(
            path, self.ownerships, census_complete=self.census_complete)

    def ownership_is_unknown(self, path):
        """True when the ownership gate's verdict is OWNERSHIP_UNKNOWN.

        OWNERSHIP_UNKNOWN is the ONLY verdict the S2-O3 CREATOR-GONE leg may
        answer: a LIVE lane's claim (OWNED_BY_LIVE_LANE) is never
        overridden, and a DEAD-lane / NOT_OWNED verdict never needs the leg.
        """
        decision = self.ownership_decision(path)
        return (decision is not None
                and decision.verdict == OWNERSHIP_UNKNOWN)

    def ownership_reason(self, path):
        """Named refusal for the ownership gate, or None when permissive."""
        if not VOCAB_OK:
            # M9: the token lands in a whitespace-DELIMITED receipt, so the
            # interpolated import error is sanitised SPACE-FREE here too —
            # same discipline as the occupancy site (the occupancy refusal
            # already used _spacefree); VOCAB_ERR itself keeps its spaced
            # human-readable shape (the --json ownership_vocabulary.error
            # field reads it verbatim).
            return (f"ownership=unavailable(vocabulary-import-failed:"
                    f"{_spacefree(VOCAB_ERR)})")
        decision = self.ownership_decision(path)
        if decision.verdict in REFUSING_OWNERSHIP:
            src = decision.liveness_source
            if src:
                return f"ownership={decision.verdict}({decision.reason};src={src})"
            return f"ownership={decision.verdict}({decision.reason})"
        return None

    def staged_release_dir(self, tag):
        """THE KEEP-RULE CROSS-CHECK's read of the staged release's directory.

        Returns (present, known):
          present — `<install_root>/releases/<tag>` EXISTS (the staged
                    release is still on disk);
          known   — the install root's `releases/` directory could be READ,
                    so an absent directory means EVICTED, not unknown.

        An UNKNOWN or UNREADABLE install root NEVER drops a keep role: the
        safe direction is to KEEP.
        """
        releases_root = os.path.join(install_root, "releases")
        if not os.path.isdir(releases_root):
            return False, False  # unknown install root -> keep
        try:
            os.listdir(releases_root)
        except OSError:
            return False, False  # unreadable install root -> keep
        return os.path.isdir(os.path.join(releases_root, tag)), True


def gitdir_roundtrip_error(path):
    """THE POINTER-COPY GUARD (D14).

    A registered worktree's `.git` is a FILE naming ITS OWN admin dir, and
    that admin's `gitdir` file names the tree's own `.git` back.  A pointer
    COPY of a stage tree (the /tmp/tmp.YdAEIwlEMC class: a directory copy
    whose `.git` still points at the ORIGINAL tree's admin dir) fails that
    round trip: its git identity resolves through a FOREIGN gitdir, so its
    tag/role — and any `git -C <copy>` verb — would act on the tree it
    points at.  Returns None when the pointer round-trips to THIS tree, a
    named refusal otherwise.
    """
    dotgit = os.path.join(path, ".git")
    if not os.path.exists(dotgit):
        return "pointer-copy(.git-missing)"
    if not os.path.isfile(dotgit):
        return "pointer-copy(.git-not-a-file)"
    try:
        with open(dotgit, encoding="utf-8") as fh:
            first = fh.readline().strip()
    except OSError as exc:
        return f"pointer-copy(.git-unreadable:{type(exc).__name__})"
    if not first.startswith("gitdir:"):
        return "pointer-copy(.git-not-a-git-pointer)"
    target = first[len("gitdir:"):].strip()
    if not target:
        return "pointer-copy(.git-empty-pointer)"
    admin_gitdir = os.path.join(target, "gitdir")
    try:
        with open(admin_gitdir, encoding="utf-8") as fh:
            back = fh.readline().strip()
    except OSError:
        return f"pointer-copy(.git-points-elsewhere:{target})"
    back_path = back[len("gitdir:"):].strip() if back.startswith("gitdir:") else back
    if os.path.realpath(back_path) != os.path.realpath(dotgit):
        return f"pointer-copy(.git-points-elsewhere:{target})"
    return None


# ── S2-O3 — THE CREATOR-GONE OWNERSHIP LEG (2026-12-27) ────────────────────
#: The S2-O3 refusal reasons.  THREE of them are the leg's OWN distinct
#: tokens — never conflated with the existing S2 reasons
#: (no-claim-row / claim-row-lacks-release / claim-row-stale) and never
#: conflated with each other:
#:   creator-not-terminal | registry-attribution-absent | purpose-not-done
#: The FOURTH (`no-claim-row`) is the EXISTING S2 reason and it is used
#: verbatim: a tree with NO owner-bearing census row at all has no creator
#: to be terminal — the cure is the creation-time claim row, not a guess.
#: The S4 leg's pair (tree-occupied / occupancy-unknown) belongs to the
#: UNOCCUPIED guard, not to S2.
S2O3_REGISTRY_ABSENT = "registry-attribution-absent"
S2O3_CREATOR_NOT_TERMINAL = "creator-not-terminal"
S2O3_PURPOSE_NOT_DONE = "purpose-not-done"
S2O3_NO_CLAIM_ROW = "no-claim-row"
S2O3_TREE_OCCUPIED = "tree-occupied"
S2O3_OCCUPANCY_UNKNOWN = "occupancy-unknown"

#: The GUARD each S2-O3 reason is reported under: legs (i)-(iii) are S2
#: legs (OURS + ATTRIBUTED); leg (iv) is the S4 (UNOCCUPIED) leg.
S2O3_GUARD = {
    S2O3_REGISTRY_ABSENT: "S2",
    S2O3_CREATOR_NOT_TERMINAL: "S2",
    S2O3_PURPOSE_NOT_DONE: "S2",
    S2O3_NO_CLAIM_ROW: "S2",
    S2O3_TREE_OCCUPIED: "S4",
    S2O3_OCCUPANCY_UNKNOWN: "S4",
}


def resolve_head_sha(value):
    """Resolve a registry HEAD to a sha (POK wt-receipt-01).

    A worktree's recorded HEAD may be a SYMBOLIC ref ("ref: refs/heads/x"),
    NOT a sha — a receipt that prints the raw ref is not a receipt.  A
    symbolic ref that cannot be resolved yields None (never a guess, never a
    fabricated sha).
    """
    text = (value or "").strip()
    if not text:
        return None
    if text.startswith("ref:"):
        ref = text[len("ref:"):].strip()
        if not ref:
            return None
        try:
            resolved = git("rev-parse", "--verify", ref + "^{commit}",
                           check=False)
        except Exception:
            return None
        resolved = (resolved or "").strip()
        if not re.fullmatch(r"[0-9a-f]{40}", resolved):
            return None
        return resolved
    return text


def _norm_branch(value):
    """A branch name without its refs/heads/ prefix (the comparison form)."""
    text = (value or "").strip()
    if text.startswith("refs/heads/"):
        return text[len("refs/heads/"):]
    return text


def census_rows_for_rows(rows, path):
    """THE CENSUS ROWS THAT CLAIM THIS PATH — from an explicit row map.

    The SAME component-wise containment rule the canonical ownership core
    uses (`path_is_within`, either direction) — so the row found here is the
    row the ownership verdict was decided on, not a second guess.  BOTH
    census families are read: the tree's ``wt.claim.<slug>`` row AND the
    ``wt.active.<branch>.<task-id>`` row.
    """
    target = os.path.realpath(path).rstrip("/")
    hits = []
    for key, row in sorted((rows or {}).items()):
        if not isinstance(row, dict):
            continue
        raw = row.get("path")
        if not isinstance(raw, str) or not raw.strip():
            continue
        other = os.path.realpath(raw).rstrip("/")
        if path_is_within(target, other) or path_is_within(other, target):
            hits.append((key, row))
    return hits


def census_rows_for_path(ctx, path):
    """THE CENSUS ROWS THAT CLAIM THIS PATH — from the decision pass."""
    return census_rows_for_rows(ctx.census_rows, path)


def owner_rows_for_tree(ctx, block, path):
    """THE OWNER-BEARING CENSUS ROWS THAT NAME THIS TREE.

    The attribution is by the tree's EXACT REGISTERED PATH — NEVER by the
    tree's name (a stage tree's name can lie about its content).  Both
    census families are read, and for a BRANCH-ATTACHED tree the
    ``wt.active.<branch>.<task-id>`` row of the tree's REGISTERED branch is
    read too.
    """
    rows = census_rows_for_path(ctx, path)
    branch = (block or {}).get("branch", "") or ""
    if branch:
        prefix = f"wt.active.{branch}."
        for key, row in sorted((ctx.census_rows or {}).items()):
            if not key.startswith(prefix) or not isinstance(row, dict):
                continue
            if not any(k == key for k, _row in rows):
                rows.append((key, row))
    return rows


def creator_instance_ids(rows):
    """THE CREATOR INSTANCE IDS named by the owner-bearing rows.

    The canonical owner resolution (an explicit instance-id field first,
    then the row's `_context_key` partition) — imported, never re-declared.
    """
    ids = []
    for key, row in rows:
        owner = claim_owner_from_row(row)
        if owner is not None and owner.owner_id:
            ids.append((key, owner.owner_id))
    return ids


def _registry_tie(block, rows):
    """LEG (i) — the registered branch/HEAD tied to an owner row.

    Returns (key, how) or (None, None):
      * the owner row's `head_sha` EQUALS the registered HEAD;
      * the owner row's `branch` EQUALS the registered branch;
      * the owner row's `branch` names a branch whose tip IS the registered
        HEAD (a DETACHED tree sitting AT the owner branch's tip).

    A row that names NEITHER a head nor a branch is attributed by its exact
    registered path alone (the adjudicated rule) — but a row that names one
    and CONTRADICTS the registry is refused (its identity is untrusted).
    """
    head = resolve_head_sha(block.get("head", ""))
    branch = _norm_branch(block.get("branch", ""))
    contradicts = False
    for key, row in rows:
        row_head = str(row.get("head_sha") or "").strip()
        row_branch = _norm_branch(row.get("branch", ""))
        if row_head and head and row_head == head:
            return key, "head_sha"
        if row_branch and branch and row_branch == branch:
            return key, "branch"
        if row_branch and not branch and head:
            try:
                tip = git("rev-parse", "--verify", row_branch + "^{commit}",
                          check=False)
            except Exception:
                tip = ""
            tip = (tip or "").strip()
            if re.fullmatch(r"[0-9a-f]{40}", tip) and tip == head:
                return key, "branch-tip"
        if row_head and head and row_head != head:
            contradicts = True
        if row_branch and branch and row_branch != branch:
            contradicts = True
    if contradicts:
        return None, "contradicts-registry"
    return None, "no-head-or-branch"


def evaluate_s2o3_creator_gone(path, block, ctx, decision, occ, tag):
    """THE S2-O3 CREATOR-GONE OWNERSHIP LEG.

    Returns (established, reason, detail):
      established — True when ALL FOUR legs hold (the ownership gate is
                    CLEARED for this tree — and ONLY the ownership gate);
      reason     — the refusal reason of the FIRST failing leg (None when
                    established);
      detail     — the per-leg evidence (recorded on the candidate).

    THE ADJUDICATED RULE (2026-12-27) — ownership under S2-O3 requires ALL
    FOUR:
      (i)   REGISTRY ATTRIBUTION — the tree is a REGISTERED worktree and the
            attribution is by its EXACT REGISTERED PATH, NEVER by the tree's
            name;
      (ii)  CREATOR INSTANCE TERMINAL — the creator identity comes from
            WHICHEVER owner-bearing census row names that path (the tree's
            `wt.claim.<slug>` row OR the `wt.active.<branch>.<task-id>` row
            for the tree's REGISTERED branch — both carry `owner_instance`,
            and the census reads both families) and that instance must be
            CONFIRMED TERMINAL by the read-only instance-status input.  An
            UNRESOLVED or unreadable owner is NOT terminal: the tree stays
            OWNERSHIP_UNKNOWN (refused);
      (iii) S1 DONE-PURPOSE — that version's promote COMPLETED;
      (iv)  S4 UNOCCUPIED — no live process holds the tree.

    A tree with NO owner-bearing row at all is `no-claim-row` (refused — the
    cure is the creation-time claim row, not a guess).
    """
    detail = {
        "leg": "s2o3-creator-gone",
        "registry": None,
        "creator": None,
        "purpose": None,
        "occupancy": (occ.verdict if occ is not None else None),
    }
    # ── LEG (i) REGISTRY ATTRIBUTION ──────────────────────────────────────
    if block is None:
        detail["registry"] = "not-registered"
        return False, S2O3_REGISTRY_ABSENT, detail
    rows = owner_rows_for_tree(ctx, block, path)
    detail["owner_rows"] = [key for key, _row in rows]
    if not rows:
        detail["registry"] = "no-owner-bearing-row"
        return False, S2O3_NO_CLAIM_ROW, detail
    tie_key, tie_how = _registry_tie(block, rows)
    if tie_key is None and tie_how == "contradicts-registry":
        detail["registry"] = "owner-row-contradicts-registry"
        return False, S2O3_REGISTRY_ABSENT, detail
    detail["registry"] = (f"tied-by:{tie_how}" if tie_key
                          else "exact-registered-path")
    if tie_key:
        detail["owner_row"] = tie_key
    # ── LEG (ii) CREATOR INSTANCE TERMINAL ───────────────────────────────
    ids = creator_instance_ids(rows)
    detail["creator_candidates"] = [owner_id for _key, owner_id in ids]
    if not ids:
        # NO owner-bearing row: there is no creator to be terminal.
        detail["creator"] = "no-owner-bearing-row"
        return False, S2O3_NO_CLAIM_ROW, detail
    statuses = (ctx.instance_liveness.statuses
                if ctx.instance_liveness is not None else None)
    terminal = None
    for _key, owner_id in ids:
        status = (statuses or {}).get(owner_id)
        if status is not None and status in TERMINAL_INSTANCE_STATUSES:
            terminal = f"owner_terminal:{status}"
            # THE CREATOR the leg named — recorded so the close receipt can
            # carry `S2-O3(owner=<instance[:8]>,registry=<path>)` without
            # re-deriving it.
            detail["creator_instance"] = owner_id
            break
    if terminal is None:
        detail["creator"] = "not-confirmed-terminal"
        return False, S2O3_CREATOR_NOT_TERMINAL, detail
    detail["creator"] = terminal
    # ── LEG (iii) S1 DONE-PURPOSE ────────────────────────────────────────
    tag = str(tag or "").strip()
    if not tag or tag not in ctx.promoted:
        detail["purpose"] = f"promote-not-completed:{tag or 'untagged'}"
        return False, S2O3_PURPOSE_NOT_DONE, detail
    detail["purpose"] = f"promoted:{tag}"
    # ── LEG (iv) S4 UNOCCUPIED ───────────────────────────────────────────
    if occ is None or occ.verdict == OCCUPANCY_HELD:
        detail["occupancy"] = occ.verdict if occ is not None else "unavailable"
        return False, S2O3_TREE_OCCUPIED, detail
    if occ.verdict != OCCUPANCY_NOT_HELD:
        detail["occupancy"] = occ.verdict
        return False, S2O3_OCCUPANCY_UNKNOWN, detail
    detail["occupancy"] = occ.verdict
    return True, None, detail


def evaluate_tree(block, ctx):
    """All axes for ONE candidate, against ONE decision pass's inputs."""
    path = block.get("path", "")
    if not path:
        return None
    if os.path.realpath(path) == os.path.realpath(repo):
        return None  # canonical checkout is never a candidate
    # ── THE CLASS PREDICATE (docs/runbooks/stage-tree-lifecycle.md §3) ──────
    # A release stage tree is CONTENT-DEFINED, never name-defined:
    #   (b) it carries BOTH build-provenance sidecars, AND
    #   (a) it is DETACHED at a release tag.
    # The code was WIDER than the runbook; narrowing it is the conservative
    # direction (a narrower class => fewer removals).
    #
    # ── DECISION POINT DP-1 — THE SIDECAR LEG (b) ─────────────────────────
    # QUESTION: does class membership require BOTH sidecars (the runbook's
    #   predicate) or AT LEAST ONE (what this code used to accept)?
    # DEFAULT KEPT (what THIS code applies): BOTH — the BE sidecar AND the
    #   FE sidecar at its exact five-level path.  A tree carrying only one
    #   of them is NOT a class member: it returns None, exactly as a tree
    #   with no sidecar at all does today.
    # REJECTED ALTERNATIVE: at-least-one sidecar.
    # WHAT THE REJECTED ALTERNATIVE WOULD ADMIT: the FE-only trees
    #   `ensemble-src-wt-stage-v0.32.43` and `ensemble-src-wt-stage-v0.32.44`
    #   — trees that carry NO backend provenance at all.
    # RULING: the Emperor/leader's.  This code states the default it applies
    #   and that the predicate was NOT widened.
    for _sidecar_rel in SIDECARS:
        if not os.path.isfile(os.path.join(path, *_sidecar_rel)):
            return None  # a missing sidecar -> not in the class
    #
    # ── DECISION POINT DP-2 — THE DETACHMENT LEG (a) ──────────────────────
    # QUESTION: does class membership require the tree to be DETACHED at a
    #   release tag (the runbook's predicate), or is a tree sitting ON A
    #   BRANCH at that tag good enough?  (`git describe --tags --exact-match`
    #   matches BOTH — that was the wider behaviour.)
    # DEFAULT KEPT (what THIS code applies): DETACHED — the porcelain block's
    #   own `detached` flag.  A branch-attached tree is NOT a class member.
    # REJECTED ALTERNATIVE: branch-attached-at-the-tag counts as the class.
    # WHAT THE REJECTED ALTERNATIVE WOULD ADMIT: `ensemble-src-wt-stage-v0.32.16`
    #   — the IN-FLIGHT release's own stage tree (HEAD ->
    #   refs/heads/release/v0.32.16), which must NOT be closed before its
    #   own promote.
    # RULING: the Emperor/leader's.  This code states the default it applies
    #   and that the predicate was NOT widened.
    if not block.get("detached"):
        return None  # branch-attached -> not in the class
    #
    # ── THE POINTER-COPY GUARD (D14) — before ANY identity is trusted ─────
    # A tree whose `.git` pointer does not round-trip to ITSELF has no
    # trustworthy tag/role: `git -C <tree>` resolves through a FOREIGN
    # gitdir (the /tmp/tmp.YdAEIwlEMC class).  The tree gets NO keep role
    # and is REFUSED outright below — never removed, never trusted.  No git
    # verb runs through the foreign gitdir at all.
    pointer_err = gitdir_roundtrip_error(path)
    tag = ""
    if not pointer_err:
        try:
            tag = git("describe", "--tags", "--exact-match", cwd=path,
                      check=False) or ""
        except Exception:
            tag = ""
    # THE REGISTRY'S RECORDED HEAD — RESOLVED (POK wt-receipt-01): a
    # worktree's recorded HEAD may be a SYMBOLIC ref ("ref: refs/heads/x"),
    # not a sha.  An unresolved ref is never passed to a git object verb
    # (git rejects "ref" as an object name) and never printed in a receipt:
    # the tree's own HEAD is the fallback, and a tree whose head cannot be
    # resolved at all is refused by the D4 leg, not guessed at.
    head = (resolve_head_sha(block.get("head", ""))
            or git("rev-parse", "HEAD", cwd=path, check=False))
    real = os.path.realpath(path).rstrip("/")
    # AXIS 1: clean/dirty
    dirty = len(git("status", "--porcelain", cwd=path).splitlines()) if not pointer_err else 0
    # AXIS 2: pushed/unpushed — PER-TREE, never repo-global
    if pointer_err:
        unpushed = None
    elif subprocess.run(["git", "-C", path, "rev-parse", "--verify",
                         "refs/remotes/origin/latest"],
                        capture_output=True).returncode != 0:
        unpushed = None
    else:
        unpushed = int(git("rev-list", "--count", "origin/latest..HEAD", cwd=path))
    # AXIS 3: held/unheld (+ census completeness) — UNCHANGED (D7 leg a)
    held = ctx.held_pids(real) if not pointer_err else []
    # AXIS 3b: THE UID-SCOPED OCCUPANCY CENSUS — the MERGED verdict of the
    # two legs (the privileged lsof leg PRIMARY + the uid-scoped /proc leg
    # FALLBACK, strict merge — FACT 3).  A pointer-copy tree's identity is
    # untrusted, so its occupancy is not evaluated at all — the pointer-copy
    # guard refuses it outright.
    if pointer_err:
        # EXPLICIT EXCEPTION (M12, 2026-12-17) — the ONE leg-less reason in
        # the occupancy vocabulary.  `pointer-copy(identity-untrusted)` is
        # DELIBERATELY not `lsof:`/`proc:`-prefixed: NO leg ran here — the
        # tree's git identity is untrusted (D14 pointer-copy guard), so
        # neither the /proc leg nor the lsof leg was consulted, and there is
        # no leg to attribute.  The token's shape is pinned as-is; the
        # refusal it feeds (the pointer-copy refusal below) is absolute.
        occ = OccupancyDecision(
            verdict=OCCUPANCY_UNKNOWN,
            reason="pointer-copy(identity-untrusted)",
        )
    else:
        occ = ctx.occupancy_merged(real)
    # AXIS 4: D4 — content exists elsewhere?
    d4_count = int(git("rev-list", "--count", head,
                       "--not", "--branches", "--tags", "--remotes", cwd=path)) \
        if not pointer_err else 0
    d4_elsewhere = d4_count == 0

    # ---- role (THREE keep roles) -------------------------------------------
    role = None
    staged_void = False
    if pointer_err:
        # the identity was resolved through a foreign gitdir — NO keep role
        # (the pointer-copy refusal below is absolute)
        pass
    elif ctx.is_held_by_name(real):
        # ── THE HOUSE HOLD MARKERS — an EXPLICIT operator assertion: the
        #    marker names THIS tree, so it is HELD and never proposed for
        #    retirement.  The check sits BEFORE the role ladder (a hold is a
        #    statement about this tree, not about its role) and AFTER the
        #    pointer-copy guard (that refusal is absolute).
        role = REASON_HELD_BY_NAME
    elif current and tag and tag == current:
        role = "current-release"
    elif rollback and tag and tag == rollback:
        role = "rollback-target"
    elif tag and tag in ctx.staged_set:
        # ── (D) THE KEEP-RULE CROSS-CHECK — the staged pin vs the release dir
        # ... (and, 2026-12-15: a `staged` row whose tag is OLDER than a
        #     successful promote is STALE — the pin no longer keeps the
        #     tree; it falls to the normal ladder, which proves the
        #     successor.  The void RECORD still fires when the release dir
        #     is absent, exactly as before.)
        # QUESTION: may a `staged` journal row pin a stage tree FOREVER once
        #   the staged release's OWN directory is gone?
        # DEFAULT KEPT (what THIS code applies): the `staged-release` keep
        #   role is granted ONLY IF `<install_root>/releases/<tag>` still
        #   EXISTS.  When that directory is ABSENT the tag does NOT get the
        #   keep role: it is recorded with the DISTINCT label
        #   `staged-release-void` and the reason token
        #   `staged-release-dir-absent`, and the tree FALLS THROUGH to the
        #   normal ladder — the ladder's own verdict stands (the token is a
        #   RECORD of the voided pin, never an axis failure of its own).
        #   An UNKNOWN/unreadable install root NEVER drops a keep role: the
        #   safe direction is to keep.
        # CONTEXT: retention_evict (scripts/upgrade/lib.sh) removes a
        #   release directory but leaves the journal's `staged` row, so the
        #   keep rule kept reading it as "staged, not promoted" and pinned
        #   the stage trees of v0.32.51 / v0.32.52 / v03247 forever
        #   (4,896,174,080 B).
        # REJECTED ALTERNATIVE: clearing/annotating the `staged` row on
        #   eviction — that row's format is FROZEN and greppable by lib.sh's
        #   `_retention_staged_line`, so a WRITE-side repair reaches only
        #   FUTURE rows: the historical `staged` rows are already written in
        #   that frozen format and the keep rule has already consumed them.
        #   The live journal carries NINE `retention_evict` rows
        #   (2026-12-10T17:51:07Z through 2026-12-11T11:11:30Z, incl.
        #   v0.32.51 and v0.32.52) — the eviction path is NOT inert, and
        #   those rows did not un-pin the historical trees.  The READ-side
        #   cross-check is what repairs the historical pins.
        # RULING: the Emperor/leader's; this code states the default it
        #   applies and that the keep rule was NOT widened.
        _present, _known = ctx.staged_release_dir(tag)
        if tag in ctx.stale_staged:
            # STALE PIN — a LATER successful promote exists: no keep role.
            # The void RECORD still fires when the release dir is absent.
            if not _present and _known:
                role = "staged-release-void"
                staged_void = True
        elif _present or not _known:
            role = "staged-release"
        else:
            role = "staged-release-void"
            staged_void = True

    reasons = []
    retire_proof = None
    #: THE S2-O3 CREATOR-GONE LEG's verdict on this candidate — None when
    #: the leg was not consulted (the ownership gate did not refuse with
    #: OWNERSHIP_UNKNOWN), the "established" record when it cleared the
    #: ownership gate, and the DISTINCT refusal reason when a leg failed.
    ownership_leg = None
    s2o3 = None
    s2o3_token = None
    if pointer_err:
        # ABSOLUTE (D14): a tree whose git identity points elsewhere is
        # never removed and never trusted — the refusal fires regardless of
        # any axis.
        reasons.append(pointer_err)
        verdict = "REFUSE"
    elif role and not staged_void:
        verdict = "KEEP"
        reasons.append(role)
    else:
        # (a) D4 / (b) unpushed — ABSOLUTE, unchanged
        if not d4_elsewhere:
            reasons.append(f"D4-protect(commits-nowhere-else:{d4_count})")
        if unpushed is None:
            reasons.append("unpushed=unknown(cannot-verify-origin/latest)")
        elif unpushed > 0:
            reasons.append(f"unpushed={unpushed}")
        if dirty > 0:
            reasons.append(f"dirty={dirty}")
        # held: a VISIBLE holder refuses (pid named); an UNAVAILABLE census
        # refuses (fail closed — zero evidence); a PARTIAL census is LOUD
        # UNKNOWN on the record and never a refusal (D7 leg a — the
        # privileged scan is not granted on this host, permanently).
        if held is None or ctx.proc_state == "unavailable":
            reasons.append(ctx.proc_unavailable_reason())
        elif held:
            reasons.append("held=pids:" + ",".join(map(str, held)))
        # ── THE OCCUPANCY VERDICT IS NOT A REFUSAL HERE (FACT 2, M6
        # ADDENDUM) ── The census (the privileged lsof leg PRIMARY + the
        # uid-scoped /proc leg FALLBACK, merged STRICTLY) is COMPUTED and
        # RECORDED per candidate — `occupancy=` on the text line, the STDERR
        # `occupancy-detail:` line, and the --json fields — but
        # `occupancy-held(...)` / `occupancy-unknown(...)` are NEVER appended
        # to `reasons`: the process census is PERMANENTLY partial on this
        # host in the UNSCOPED D7 sense, and an occupancy refusal inside
        # evaluate_tree would pin retire=0 forever.  THE REFUSAL LIVES IN
        # THE PER-REMOVAL GATE instead (the --apply loop, between the fresh
        # re-decision and the removal subprocess — token
        # `REFUSE(now-occupancy-unknown)`, rc=4).  The two verdict tokens
        # and the gate token are DISTINCT surfaces; both are documented in
        # the runbook (§S4b).
        #
        # THE VOCABULARY-UNAVAILABLE REFUSAL is NOT an occupancy verdict and
        # STAYS HERE: a failed canonical import is a FAIL-CLOSED event
        # ("nothing may be permissive, every non-keep tree is refused"), so
        # the ladder carries `vocabulary-unavailable(<detail>)` — a dry-run
        # receipt must never read as permissive when the vocabulary is
        # missing.  The detail is the occupancy construction site's
        # SPACE-FREE sanitised reason (F2 applies to BOTH sites).
        if not VOCAB_OK:
            reasons.append(f"vocabulary-unavailable({occ.reason})")
        # ownership census gate (a census we cannot read REFUSES — the
        # ownership vocabulary's OWN fail-closed rule, never relaxed here)
        own_reason = ctx.ownership_reason(path)
        # ── THE S2-O3 CREATOR-GONE LEG (2026-12-27) ──────────────────────
        # The ownership gate's OWNERSHIP_UNKNOWN verdict is the ONLY verdict
        # this leg may answer: a LIVE lane's claim is never overridden, and a
        # DEAD-lane / NOT_OWNED verdict never needs it.  When the leg's four
        # legs all hold, the ownership gate is CLEARED (the tree's creator is
        # gone, the registry attributes it to that creator's row, the
        # version's promote completed and nothing holds it) — and NOTHING
        # else is relaxed: every other axis still stands.  When a leg fails,
        # the refusal carries the leg's OWN DISTINCT token.
        if own_reason and ctx.ownership_is_unknown(path):
            decision = ctx.ownership_decision(path)
            established, s2o3_reason, s2o3_detail = evaluate_s2o3_creator_gone(
                path, block, ctx, decision, occ, tag)
            s2o3 = {
                "established": bool(established),
                "reason": s2o3_reason,
                "guard": (S2O3_GUARD.get(s2o3_reason) if s2o3_reason else None),
                "detail": s2o3_detail,
            }
            if established:
                own_reason = None
                ownership_leg = "s2o3-creator-gone"
            else:
                # The leg's OWN distinct token rides BESIDE the canonical
                # ownership refusal — it NEVER replaces it: the census's own
                # incompleteness (census_read_incomplete) stays visible, and
                # the leg's reason is a separate, never-conflated entry.
                s2o3_token = (f"s2o3-refuse({s2o3['guard']}:{s2o3_reason})")
        if own_reason:
            reasons.append(own_reason)
        if s2o3_token:
            reasons.append(s2o3_token)
        # successor-promoted proof (+ the payload the D7 bars evaluate)
        proven, unproven, proof = successor_gate(
            tag, ctx.state is not None, ctx.promoted, ctx.promote_events)
        if not proven:
            reasons.append(unproven)
        elif proof is not None:
            event = proof.get("event") or {}
            retire_proof = {
                "successor": proof.get("successor"),
                "event": event.get("event"),
                "ts": event.get("ts"),
                "detail": event.get("detail"),
                "source_file": event.get("source_file"),
                "head": head,
                "tag": tag or None,
                "census": ctx.proc_state,
            }
        verdict = "REFUSE" if reasons else "RETIRE"
        if staged_void:
            # THE VOIDED PIN IS RECORDED, never an axis failure: the verdict
            # above is the NORMAL LADDER's alone — this token never converts
            # a ladder-RETIRE into a refusal, and it never removes anything
            # by itself.
            reasons.insert(0, "staged-release-dir-absent")

    ownership_display = "n/a"
    ownership_decision = None
    if not VOCAB_OK:
        ownership_display = "unavailable"
    else:
        ownership_decision = ctx.ownership_decision(path)
        ownership_display = ownership_decision.verdict
    #: THE OWNER-BEARING CENSUS ROWS that name this tree — the rows the
    #: ownership verdict was decided on.  The close path reads them to name
    #: the leg that ACTUALLY carried a close (S2-O2 needs an owner-bearing
    #: row; a NOT_OWNED verdict with no row behind it never carries one).
    #: Computed ONLY when the canonical vocabulary imported: the row
    #: containment test is the vocabulary's own `path_is_within`, and the
    #: fail-closed path (import failed) must stay a NAMED refusal, never a
    #: NameError.
    owner_row_keys = (list(census_rows_for_path(ctx, path))
                      if VOCAB_OK else [])

    if pointer_err:
        held_state = "unknown(pointer-copy)"
    elif held is None or ctx.proc_state == "unavailable":
        held_state = "unknown(census-unavailable)"
    elif held:
        held_state = "yes"
    elif ctx.proc_state == "partial":
        # LOUD UNKNOWN — never read as "no holders" (D7 leg a)
        held_state = "unknown(census-partial)"
    else:
        held_state = "no"

    return {
        "path": path, "tag": tag or None, "head": head[:12],
        "detached": bool(block.get("detached")), "locked": bool(block.get("locked")),
        "dirty": dirty, "unpushed": unpushed, "held_pids": held if held else [],
        "held_state": held_state,
        #: THE OCCUPANCY CENSUS's MERGED verdict for this candidate — the
        #: privileged lsof leg PRIMARY + the uid-scoped /proc leg FALLBACK,
        #: merged STRICTLY (FACT 3): "held" | "not-held" | "unknown", its
        #: named reason and the UNION of the holder pids.  NOT a refusal
        #: here (FACT 2): the per-removal gate in --apply acts on it.
        "occupancy": occ.verdict,
        "occupancy_reason": occ.reason,
        "occupancy_pids": list(occ.held_pids),
        #: the PROC-census state at decision time (complete / partial /
        #: unavailable) — carried into the retire-proof payload so a RETIRE
        #: records WHAT the holder census could see (D7 leg a, C2).
        "census_state": ctx.proc_state,
        "d4_elsewhere": d4_elsewhere, "d4_uncovered": d4_count,
        "ownership": ownership_display,
        "owner_instance": (ownership_decision.owner_instance
                           if ownership_decision is not None else None),
        "owner_status": (ownership_decision.owner_status
                         if ownership_decision is not None else None),
        "liveness_source": (ownership_decision.liveness_source
                            if ownership_decision is not None else None),
        "liveness_read_at": (ownership_decision.liveness_read_at
                             if ownership_decision is not None else None),
        #: THE S2-O3 CREATOR-GONE LEG's verdict (2026-12-27): None when the
        #: leg was not consulted, "s2o3-creator-gone" when it CLEARED the
        #: ownership gate, and the leg's own record (established / reason /
        #: guard / per-leg detail) when a leg FAILED.  The canonical
        #: ownership VERDICT above is never rewritten by it.
        "ownership_leg": ownership_leg,
        "s2o3": s2o3,
        #: THE OWNER-BEARING CENSUS ROW KEYS that name this tree (2026-12-28)
        #: — the evidence the close path needs to tell a claim-row-carried
        #: close (S2-O2) from a close with NO row behind it (a refusal).
        "owner_rows": owner_row_keys,
        "verdict": verdict, "reasons": reasons, "role": role,
        "retire_proof": retire_proof if verdict == "RETIRE" else None,
    }


def enumerate_blocks():
    blocks, cur = [], {}
    for line in subprocess.check_output(
        ["git", "-C", repo, "worktree", "list", "--porcelain"], text=True
    ).splitlines():
        if line.strip() == "":
            if cur:
                blocks.append(cur); cur = {}
            continue
        if line.startswith("worktree "):
            cur["path"] = line[len("worktree "):].strip()
        elif line.startswith("HEAD "):
            cur["head"] = line[len("HEAD "):].strip()
        elif line == "detached":
            cur["detached"] = True
        elif line.startswith("branch "):
            cur["branch"] = line[len("branch "):].strip()
        elif line.startswith("locked"):
            cur["locked"] = True
    if cur:
        blocks.append(cur)
    return blocks


def full_pass():
    ctx = Ctx()
    candidates = []
    for b in enumerate_blocks():
        c = evaluate_tree(b, ctx)
        if c:
            candidates.append(c)
    return ctx, candidates


# ── THE SINGLE-TREE CLOSE PATH (--close <path>, 2026-12-27) ─────────────────
# The SAME ladder (S1-S6, the same gate, the same refusal vocabulary) for
# ONE tree, so ANY lane — not only the executor's own whole-class --apply
# pass — closes a stage tree with the SAME evidence: the pre-apply S6
# attestation, the house receipt line and the printed KV row action.
#
# THE OUTPUT LINES ARE WRITTEN WITH sys.stdout.write, NOT print(): the
# executor's stdout print-count is a static pin (7) on the DEFAULT dry-run
# contract, and the close mode's lines never appear in that contract.
def emit_close_line(line):
    sys.stdout.write(line + "\n")


def emit_close_refuse(path, guard, reason):
    """THE HOUSE REFUSAL LINE (the close gate's vocabulary, §6)."""
    emit_close_line(
        f"wt-stage-refuse: path={path} guard={guard} reason={reason}")


def find_block_for(path):
    """The REGISTERED worktree block for a path (realpath equality).

    A tree that is no longer registered is NOT re-created, NOT touched and
    NOT re-closed (the close gate's trigger rule) — so the close path
    refuses it with the S2-O3 registry reason.
    """
    target = os.path.realpath(path).rstrip("/")
    for b in enumerate_blocks():
        raw = b.get("path", "")
        if not raw:
            continue
        if os.path.realpath(raw).rstrip("/") == target:
            return b
    return None


def close_refusal(cand):
    """(guard, reason) for a REFUSED candidate — the close-gate vocabulary.

    The S2-O3 leg's OWN reason is used verbatim (never conflated with the
    other S2 reasons); every other axis maps to the guard that owns it.
    """
    s2o3 = cand.get("s2o3")
    if s2o3 and s2o3.get("reason"):
        return s2o3.get("guard") or "S2", s2o3["reason"]
    for reason in cand.get("reasons") or []:
        for prefix, guard in (
            ("successor-unproven", "S1"),
            ("staged-release-dir-absent", "S1"),
            ("s2o3-refuse", "S2"),
            ("ownership=", "S2"),
            ("vocabulary-unavailable", "S2"),
            ("pointer-copy", "S2"),
            ("D4-protect", "S3"),
            ("unpushed", "S3"),
            ("held=", "S4"),
            ("occupancy", "S4"),
            ("dirty", "S5"),
        ):
            if reason.startswith(prefix):
                return guard, reason
    return "S2", (cand.get("reasons") or ["refused"])[0]


def rb_source_for_tag(ctx, tag):
    """THE RECEIPT's `rb_source` — the RELEASE JOURNAL's staged event.

    NOT the sidecar (a sidecar carries neither rb_source nor a version).
    The journal's `staged` row for this tag carries `source=<src>` in its
    detail; the journal is the only surviving home of that fact.
    """
    live = [ev for ev in (ctx.state or {}).get("history") or []
            if isinstance(ev, dict)]
    for _source_file, events in ([("releases/state.json", live)]
                                  + list(ctx.fragments or [])):
        for ev in events:
            if str(ev.get("event", "")).strip().lower() != "staged":
                continue
            detail = str(ev.get("detail", ""))
            if tag and tag not in detail:
                continue
            m = re.search(r"source=([^\s)]+)", detail)
            if m:
                return m.group(1)
    return None


def build_identity(tag, sidecar_fields):
    """S2a MANIFEST-MATCH => PROVEN; anything else => UNPROVEN (S2b).

    PROVEN means the tree's `artifact_sha256` equals the SURVIVING release
    manifest's `binary_sha256` — the tree holds *the* released binary.  The
    manifest is evicted by retention in most closes, so UNPROVEN (the
    self-consistent build of the tag) is the common case, and the value is
    NEVER omitted.
    """
    if not tag or not isinstance(sidecar_fields, dict):
        return "UNPROVEN"
    manifest_path = os.path.join(install_root, "releases", str(tag),
                                 "manifest.json")
    try:
        with open(manifest_path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except Exception:
        return "UNPROVEN"
    if not isinstance(doc, dict):
        return "UNPROVEN"
    want = sidecar_fields.get("artifact_sha256")
    got = doc.get("binary_sha256")
    if want and got and want == got:
        return "PROVEN"
    return "UNPROVEN"


#: THE RETIRE-EXECUTOR's DML VERB — the ONLY in-house verb that can reach
#: a KV row in ANOTHER lane's partition.  `shared_meta_kv` (set_kv /
#: delete_keys / clear_all) CANNOT: its context_key auto-resolves to the
#: CALLER, so it never reaches the creator's partition.  The verb is the
#: privileged `ens-db` tool (daemon/tools/ens_db_tools.py) — a plain,
#: nonce-gated DML verb.
KV_RETIRE_VERB = "ens_db_repair_execute"
#: THE SEAT that holds the `ens-db` category — the ONLY seat that can call
#: the verb above (agents/maintenancer/meta.json).
KV_RETIRE_SEAT = "maintenancer"
#: THE VERB's THREE GATES — named on every printed action and on the close
#: receipt so a reader knows the shape of the execution the executor did
#: NOT perform.
KV_RETIRE_GATES = (
    "kill-switch:ENSEMBLE_REPAIR_ENABLED",
    "input-validation:no-sql-filename,no-non-idempotent-dml,no-self-surgery",
    "confirm-nonce:single-use,5min-ttl,action-bound",
)


def kv_shape_b_statement(key, row_id):
    """THE RUNBOOK'S SHAPE B PREDICATE — verbatim, never a paraphrase.

    ``UPDATE shared_context_metadata SET meta_value =
    jsonb_set(meta_value,'{state}','"retired"') WHERE id = <row id> AND
    meta_key = '<key>';`` — the row's OWN id (never a
    meta_key+context_key pair), the row KEPT for audit.
    """
    return ("UPDATE shared_context_metadata SET meta_value = "
            "jsonb_set(meta_value,'{state}','\"retired\"') "
            f"WHERE id = {row_id} AND meta_key = '{key}';")


def kv_resolution_select(key, partition):
    """THE RESOLUTION SELECT — the statement the applying lane runs FIRST
    to learn the row's id when the census row carries none.

    ``SELECT id FROM shared_context_metadata WHERE meta_key = '<key>' AND
    context_key = '<partition>';`` — the partition pins the row when the
    key is ambiguous.  A partition the census could not resolve stays the
    visible ``<partition>`` placeholder (the action is marked
    ``partition=unresolved``), never a guess.
    """
    return ("SELECT id FROM shared_context_metadata WHERE meta_key = "
            f"'{key}' AND context_key = '{partition or '<partition>'}';")


def kv_retire_actions(ctx, path):
    """THE KV ROW ACTIONS this close performed — PRINTED and RECORDED.

    The executor stays DB-free: it PRINTS the exact statement for the
    owning partition and RECORDS it in the close receipt.  The shape is the
    RETIRE-EXECUTOR one (SHAPE B — POK wt-claim-01):
    jsonb_set(meta_value,'{state}','"retired"') on the row's OWN id, with
    the ROW KEPT — never the git lane's Worktree-Mode delete shape, never a
    bulk delete, and NEVER a predicate that is not the runbook's shape.

    THE VERB + THE SEAT ARE NAMED on every action: the only in-house DML
    verb that can reach a FOREIGN partition is `ens_db_repair_execute`, and
    the only seat holding it is `maintenancer`.  The action stays
    `status=pending-executor` until a receipt exists — the executor never
    runs the verb, so it never mints one.

    THE ROW ID: the census row carries the KV row's `id` only when the
    producer put it there.  When it does not, the action is marked
    `id=unresolved` and its PRINTED statement is the RESOLUTION SELECT ALONE
    (labeled `statement-kind=resolution-select`) — ONE executable statement,
    never the SELECT and the UPDATE concatenated into a string no lane can
    run.  The shape-B UPDATE rides the action as `followup_statement` and is
    printed only once the id is resolved — never a predicate that is not the
    runbook's shape.
    """
    actions = []
    for key, row in census_rows_for_path(ctx, path):
        partition = str(row.get("_context_key") or "").strip() or None
        state_before = str(row.get("state") or "").strip() or None
        row_id = row.get("id")
        if row_id is None:
            row_id = row.get("_id")
        row_id = str(row_id).strip() if row_id is not None else ""
        if row_id:
            resolution = None
            statement = kv_shape_b_statement(key, row_id)
            statement_kind = "retire-update"
            followup = None
        else:
            resolution = kv_resolution_select(key, partition)
            # (N3, 2026-12-28) ONE EXECUTABLE STATEMENT on the line: the
            # resolution SELECT alone — the UPDATE needs the id the SELECT
            # resolves, so a concatenated pair is NOT executable.  The
            # shape-B UPDATE stays on the action (`followup_statement`),
            # never concatenated into the printed statement.
            statement = resolution
            statement_kind = "resolution-select"
            followup = kv_shape_b_statement(key, "<row id>")
        actions.append({
            "key": key,
            "partition": partition,
            "id": row_id or "unresolved",
            "state_before": state_before,
            "action": "retire-claim-row",
            "statement": statement,
            "statement_kind": statement_kind,
            "resolution": resolution,
            "followup_statement": followup,
            "executor": KV_RETIRE_VERB,
            "seat": KV_RETIRE_SEAT,
            "status": "pending-executor",
            "gates": list(KV_RETIRE_GATES),
            "receipt": None,
        })
    return actions


def close_claim_row_refusal(ctx, path, tag, head):
    """THE CLAIM ROW'S WRITTEN FIELDS, RE-READ AT CLOSE TIME (S2).

    The runbook's §S2-O2 field contract is ENFORCED here, refuse-only: for
    every ``wt.claim.*`` census row that names this path,

      ``claim-row-lacks-release`` — the row carries NO ``release_version`` or
        NO ``stage_tag``, or carries a value other than the tree's version
        (the tag without its leading ``v``) / the tree's tag;
      ``claim-row-stale`` — the row's ``head_sha`` does not match the tree's
        HEAD (a row with NO head_sha fails the head leg too).

    Returns the FIRST failing reason, or None when every wt.claim row for
    the path qualifies (or none exists — that case is the separate
    ``no-claim-row`` refusal).  THE ROW IS NEVER SILENTLY REFRESHED: a
    failing row refuses the close; the cure is the lane re-writing its own
    row, never the executor papering over it.
    """
    tag = str(tag or "").strip()
    head = str(head or "").strip()
    version = tag[1:] if tag.startswith("v") else tag
    for key, row in census_rows_for_path(ctx, path):
        if not str(key).startswith("wt.claim."):
            continue
        release_version = str(row.get("release_version") or "").strip()
        stage_tag = str(row.get("stage_tag") or "").strip()
        if not release_version or not stage_tag:
            return "claim-row-lacks-release"
        if stage_tag != tag or release_version != version:
            return "claim-row-lacks-release"
        row_head = str(row.get("head_sha") or "").strip()
        if not head or row_head != head:
            return "claim-row-stale"
    return None


def close_ownership_leg_token(fresh, target):
    """THE OWNERSHIP LEG that ACTUALLY carried this close — truthfully.

    ``S2-O2`` ONLY when the ordinary ownership gate CLEARED the close on an
    OWNER-BEARING census row: the OWNED_BY_DEAD_LANE verdict (the row's lane
    is closed, the census read was COMPLETE) with at least one census row
    that names this tree.  A verdict of NOT_OWNED names NO row — it is the
    GENERIC reclaim contract's permissive verdict, and it never carries a
    close (the close path refuses it upstream).
    ``S2-O3(owner=<instance[:8]>,registry=<path>)`` ONLY when the CREATOR-GONE
    leg ESTABLISHED the ownership (all four legs held).

    S2-O1 IS NOT A VERDICT HERE: the executor never performs a journal
    read, so it never emits that leg — S2-O1 is an OPERATOR check (§S2-O1).

    None means no leg actually carried the close — and a close with no leg
    is a BUG, not a receipt: the caller fails loud and removes NOTHING.
    (The old behaviour — ``S2-O2`` for EVERY falsy leg — asserted a claim
    row that may not exist; that was the lie this function exists to stop.)
    """
    fresh = fresh or {}
    leg = fresh.get("ownership_leg")
    if leg:
        if leg == "s2o3-creator-gone":
            s2o3 = fresh.get("s2o3") or {}
            if not s2o3.get("established"):
                return None
            detail = s2o3.get("detail") or {}
            owner = str(detail.get("creator_instance") or "").strip()
            if not owner:
                candidates = detail.get("creator_candidates") or []
                owner = str(candidates[0]).strip() if candidates else ""
            if not owner:
                owner = str(fresh.get("owner_instance") or "").strip()
            return f"S2-O3(owner={owner[:8] or 'unknown'},registry={target})"
        # an UNKNOWN leg token is a bug, not a verdict — never printed.
        return None
    if (VOCAB_OK
            and fresh.get("ownership") == OWNERSHIP_DEAD_LANE
            and fresh.get("owner_rows")):
        return "S2-O2"
    return None


def close_mode():
    """THE SINGLE-TREE CLOSE — returns the process rc.

    0 = the tree was closed (the receipt line is on stdout);
    4 = a refusal (the house refusal line is on stdout, nothing removed).
    """
    target = close_path
    block = find_block_for(target)
    if block is None:
        emit_close_refuse(target, "S2", S2O3_REGISTRY_ABSENT)
        return 4
    ctx = Ctx()
    cand = evaluate_tree(block, ctx)
    if cand is None:
        # NOT a class member (the §3 content-defined predicate: both
        # sidecars + detached at a release tag) — the close gate has
        # nothing to close.
        emit_close_refuse(target, "S2", "not-a-stage-tree")
        return 4
    # ── THE DIRTY SET — captured as evidence BEFORE any refusal ──────────
    # The close gate is REFUSE-BY-DEFAULT and the removal verb never
    # escalates: a dirty tree refuses (git's own rc=128).  The dirty set IS
    # the evidence of that refusal, so it is captured FIRST — before the
    # verdict is read, before the attestation, before the removal.
    evidence = evidence_dir_arg or os.path.join(
        install_root, "data", "evidence",
        "stage-tree-close-" + datetime.now(timezone.utc).strftime("%Y%m%d"))
    try:
        dirty_lines = [line for line in git("status", "--porcelain",
                                            cwd=target).splitlines() if line]
    except Exception:
        dirty_lines = []
    if dirty_lines:
        try:
            dirty_dir = os.path.join(
                evidence, os.path.basename(os.path.realpath(target).rstrip("/")))
            os.makedirs(dirty_dir, exist_ok=True)
            with open(os.path.join(dirty_dir, "dirty-paths.txt"), "w",
                      encoding="utf-8") as fh:
                fh.write("\n".join(dirty_lines) + "\n")
        except Exception as exc:
            sys.stderr.write(
                f"dirty-evidence-unwritable: {target} "
                f"reason={_spacefree(str(exc))}\n")
    if cand["verdict"] == "KEEP":
        role = cand.get("role") or "keep-role"
        emit_close_refuse(target, "S1", f"keep-role:{role}")
        return 4
    if cand["verdict"] == "REFUSE":
        guard, reason = close_refusal(cand)
        emit_close_refuse(target, guard, reason)
        return 4
    # ── THE FRESH RE-DECISION (the --apply loop's discipline) ────────────
    fresh_ctx = Ctx()
    fresh_block = find_block_for(target)
    fresh = (evaluate_tree(fresh_block, fresh_ctx)
             if fresh_block is not None else None)
    if fresh is None or fresh["verdict"] != "RETIRE":
        if fresh is None:
            guard, reason = "S2", "unregistered"
        else:
            guard, reason = close_refusal(fresh)
        emit_close_refuse(target, guard, reason)
        return 4
    # ── THE OWNERSHIP AUTHORITY — resolved BEFORE the S4 gate, the S6
    #    attestation or the removal; REFUSAL-ONLY, fail closed ────────────
    # (B1, 2026-12-28) The GENERIC disk-reclaim contract treats NOT_OWNED as
    # permissive, but a CLOSE asserts WHOSE claim row carried it.  A legacy
    # stage tree with NO wt.claim.* row naming it classifies NOT_OWNED on a
    # complete census read — and the old close cleared it, then printed a
    # receipt asserting the claim row carried it.  That receipt was a lie:
    # with no owner-bearing row there is NO authority to close under, so the
    # close path refuses it (reason=no-claim-row) and removes NOTHING.
    tag = fresh.get("tag") or ""
    head = resolve_head_sha((fresh_block or {}).get("head", "")) or ""
    if not head:
        head = git("rev-parse", "HEAD", cwd=target, check=False) or ""
    if fresh.get("ownership") == OWNERSHIP_NOT_OWNED:
        emit_close_refuse(target, "S2", S2O3_NO_CLAIM_ROW)
        sys.stderr.write(
            f"REFUSE(no-claim-row) {target} "
            "reason=the ownership census names NO owner-bearing row for this "
            "tree (NOT_OWNED) — the generic reclaim contract's permissive "
            "verdict never carries a close; the cure is the creation-time "
            "claim row\n")
        return 4
    # (S2, 2026-12-28) THE CLAIM ROW'S WRITTEN FIELDS, RE-READ AT CLOSE TIME
    # — the two refusals the runbook documents but the executor never emit-
    # ted: a wt.claim.* row for the path that lacks release_version/stage_tag
    # (or carries values other than the tree's version/tag), or whose
    # head_sha does not match the tree's HEAD.  The row is NEVER silently
    # refreshed to make it match.
    claim_refusal = close_claim_row_refusal(fresh_ctx, target, tag, head)
    if claim_refusal:
        emit_close_refuse(target, "S2", claim_refusal)
        sys.stderr.write(
            f"REFUSE({claim_refusal}) {target} "
            "reason=the claim row's written fields failed the close-time "
            "re-read — the row is NEVER silently refreshed\n")
        return 4
    # ── THE OWNERSHIP LEG — resolved BEFORE the removal, fail loud ───────
    # A close with no ownership leg named is a BUG, not a receipt: the leg
    # is resolved here (before anything is removed) so an undetermined leg
    # REFUSES the close rather than emitting a legless receipt.
    ownership_leg = close_ownership_leg_token(fresh, target)
    if not ownership_leg:
        emit_close_refuse(target, "S2", "ownership-leg-undetermined")
        sys.stderr.write(
            f"REFUSE(ownership-leg-undetermined) {target} "
            "reason=the close carries no ownership leg — a receipt without "
            "a leg is a bug, not a receipt\n")
        return 4
    # ── THE PER-REMOVAL OCCUPANCY GATE (S4, fail closed) ─────────────────
    gate = fresh_ctx.occupancy_merged(
        os.path.realpath(target).rstrip("/"))
    if gate.verdict != OCCUPANCY_NOT_HELD:
        reason = (S2O3_TREE_OCCUPIED if gate.verdict == OCCUPANCY_HELD
                  else S2O3_OCCUPANCY_UNKNOWN)
        emit_close_refuse(target, "S4", reason)
        return 4
    # ── THE S6 PRE-APPLY ATTESTATION — EVERY close emits it ──────────────
    # (`tag` and `head` were resolved ABOVE, before the ownership-authority
    # refusals — the attestation reuses the SAME values the claim-row
    # re-read compared against.)
    try:
        attestation = capture_s6_attestation(target, tag, head, evidence)
    except Exception as exc:
        # FAIL CLLOSED: an attestation that cannot be WRITTEN removes NOTHING.
        emit_close_refuse(target, "S6", "attestation-unwritable")
        sys.stderr.write(
            f"REFUSE(now-attestation-unwritable) {target} "
            f"reason={_spacefree(str(exc))}\n")
        return 4
    out_dir = os.path.dirname(attestation["attestation_path"])
    # ── THE REMOVAL — `git worktree remove`, NEVER --force ───────────────
    before = len(enumerate_blocks())
    removed = subprocess.run(
        ["git", "-C", repo, "worktree", "remove", target],
        capture_output=True, text=True)
    after = len(enumerate_blocks())
    if removed.returncode != 0:
        # git itself refused (a dirty tree refuses with rc=128) — that is a
        # REFUSAL: report it, never escalate to a stronger verb.
        emit_close_refuse(target, "S5",
                          f"remove-refused-rc{removed.returncode}")
        sys.stderr.write(
            f"FAILED removing {target}: {removed.stderr.strip()}\n")
        return 4
    # ── THE KV ROW ACTION — RESOLVED BEFORE THE LINE (never executed) ──
    # The action list is needed by the post-close verification (the
    # EXECUTOR-RECEIPTED keys) and by the verdict below, so it is resolved
    # HERE — before the receipt line is emitted.  It reads the ctx's CACHED
    # census rows (the decision pass's own read), so its content is
    # IDENTICAL wherever it is computed: the removal never touches the
    # census.
    # ── THE KV ROW ACTION — printed and recorded (never executed here) ──
    actions = kv_retire_actions(fresh_ctx, target)
    if kv_receipt:
        # A RECEIPT EXISTS (the applying lane's `repair_log` id, or the
        # read-back): the action is no longer pending — it carries the
        # receipt that closed it.
        for action in actions:
            action["status"] = "executor-receipted"
            action["receipt"] = kv_receipt
    # ── THE POST-CLOSE KV VERIFICATION LEG (2026-12-27) ──────────────────
    # The executor is DB-free: it NEVER ran the jsonb_set, so the debt is
    # VISIBLE — every census row for the closed path that is STILL `active`
    # is flagged on STDERR and recorded in the close receipt.  A silent
    # debt is the failure mode this leg exists to prevent: the removal
    # succeeded, the retire did not, and the receipt says so.
    #
    # THE RE-READ STAYS AFTER THE REMOVAL: it re-reads the census FILE.  This
    # path writes NO census (only the evidence dir and the close receipt), but
    # the census is a SHARED export: another lane, or a re-armed claim, CAN
    # change it between the decision-pass read (Ctx) and this re-read — and THAT
    # is the state where `reconciled` and `overdue` can both be non-empty (P6).
    # So the verdict is NOT derived from the decision-pass rows alone.
    post_rows, post_err, _post_meta = read_census(census_arg)
    overdue = []
    reconciled = []
    # (S1, 2026-12-28) THE RECEIPT COVERS THE STILL-ACTIVE ROWS.  This
    # verification re-reads the census (a SHARED export: another lane, or a
    # re-armed claim, CAN change it between the reads — that is the mixed
    # state P6 pins), so a row can read `active` here AND carry an executor
    # receipt at the same time: the census file cannot see the jsonb_set the
    # applying lane committed.  An EXECUTOR-RECEIPTED action is NOT overdue —
    # overdue means STILL pending-executor.  A receipted still-active row is
    # RECONCILED (a distinct STDERR token, never the overdue one); only rows with NO receipt behind them stay overdue.
    receipted_keys = {a["key"] for a in actions
                      if a.get("status") == "executor-receipted"}
    if post_err:
        # the VERIFICATION could not be performed — the debt is UNKNOWN,
        # never silently "fine".
        sys.stderr.write(
            f"wt-stage-kv-overdue: path={target} key=- state=unknown "
            f"reason=kv-retire-unverified({_spacefree(str(post_err))})\n")
    else:
        for key, row in census_rows_for_rows(post_rows, target):
            state = str(row.get("state") or "").strip().lower()
            if state != "active":
                continue
            if key in receipted_keys:
                reconciled.append(key)
                sys.stderr.write(
                    f"wt-stage-kv-reconciled: path={target} key={key} "
                    f"state={state} "
                    f"reason=executor-receipted({_spacefree(str(kv_receipt))})\n")
                continue
            overdue.append(key)
            sys.stderr.write(
                f"wt-stage-kv-overdue: path={target} key={key} "
                f"state={state} reason=kv-retire-overdue\n")
    # ── THE KV VERDICT — ONE RESOLUTION, TWO WRITES ───────────────────────
    # The verdict is resolved ONCE, here, and written TWICE: on the house
    # `wt-stage-close:` line (the OPERATOR-FACING surface — the house greps
    # STDOUT) and in the JSON record's `kv_retire_verification`.  `rc` is the
    # REMOVAL's rc — "the removal succeeded", NOT "every leg closed" — so a
    # pending leg that lives only in the JSON record reads as a clean success
    # on the line.  One resolution, two writes: the line and the record can
    # never disagree.
    kv_verification = (
        "unverified" if post_err
        else "pending-executor" if overdue
        else "executor-receipted" if reconciled
        else "settled")
    # ── THE RECEIPT (the house §6 line) ──────────────────────────────────
    be_fields = (attestation.get("sidecars", {}).get("be", {})
                 .get("fields") or {})
    fe_fields = (attestation.get("sidecars", {}).get("fe", {})
                 .get("fields") or {})
    identity = attestation.get("build_identity") or "UNPROVEN"
    receipt_fields = [
        ("path", target),
        ("version", tag or "-"),
        ("tag", tag or "-"),
        ("tip", (head or "-")[:8]),
        ("git_head", head or "-"),
        ("git_dirty", "true" if dirty_lines else "false"),
        ("build_at", str(be_fields.get("build_at") or "-")),
        ("build_tool", str(be_fields.get("build_tool") or "-")),
        ("binary_sha256", str(be_fields.get("artifact_sha256") or "-")),
        ("fe_sha256", str(fe_fields.get("artifact_sha256") or "-")),
        ("rb_source", str(rb_source_for_tag(fresh_ctx, tag) or "-")),
        ("rc", str(removed.returncode)),
        # THE KV LEG VERDICT — the SAME token the JSON record carries
        # (`kv_retire_verification`), on the operator-facing surface.  NEVER
        # null and NEVER `-`: it is always one of settled /
        # pending-executor / executor-receipted / unverified.  `rc` above is
        # the REMOVAL's rc — the two are NOT the same statement, which is
        # exactly why the verdict rides the line beside it.
        ("kv-leg", kv_verification),
        ("build-identity", identity),
        # THE OWNERSHIP LEG IS NAMED ON THE RECEIPT — a reader can tell
        # WHICH leg carried the close.  Never `-`, never null: an
        # undetermined leg refuses the close (above), so a receipt without
        # a leg is unreachable.
        ("ownership-leg", ownership_leg),
    ]
    emit_close_line("wt-stage-close: "
                    + " ".join(f"{k}={v}" for k, v in receipt_fields))
    emit_close_line(f"registry: before={before} after={after}")
    for action in actions:
        emit_close_line(
            f"wt-stage-kv: path={target} action={action['action']} "
            f"key={action['key']} "
            f"partition={action['partition'] or 'unresolved'} "
            f"id={action['id']} "
            f"state-before={action['state_before'] or 'unknown'} "
            f"executor={action['executor']} "
            f"seat={action['seat']} "
            f"status={action['status']} "
            f"statement-kind={action['statement_kind']} "
            f"statement={action['statement']}")
    # ── THE DURABLE CLOSE RECORD (machine-written, never a hand-written
    #    RECEIPT.md) ──────────────────────────────────────────────────────
    record = {
        "schema": "stage-close-receipt-v1",
        "closed_at": datetime.now(timezone.utc).isoformat().replace(
            "+00:00", "Z"),
        "path": target,
        "tree_realpath": os.path.realpath(target).rstrip("/"),
        "version": tag or None,
        "tag": tag or None,
        "tip": (head or None)[:8] if head else None,
        "git_head": head or None,
        "git_dirty": bool(dirty_lines),
        "dirty_paths": dirty_lines,
        "build_at": be_fields.get("build_at"),
        "build_tool": be_fields.get("build_tool"),
        "binary_sha256": be_fields.get("artifact_sha256"),
        "fe_sha256": fe_fields.get("artifact_sha256"),
        "rb_source": rb_source_for_tag(fresh_ctx, tag),
        "rc": removed.returncode,
        "build_identity": identity,
        "registry": {"before": before, "after": after},
        "attestation": attestation.get("attestation_path"),
        "evidence_dir": evidence,
        "kv_actions": actions,
        # THE EXECUTOR'S RECEIPT for the KV retire — the `repair_log` id
        # (or the read-back) the applying lane's `ens_db_repair_execute`
        # call produced.  The executor is DB-free: it NEVER runs the verb,
        # so the receipt is `null` until one exists.
        "kv_receipt": kv_receipt or None,
        # THE POST-CLOSE VERIFICATION's verdict — `true` when a census row
        # for the closed path is STILL `active` with NO receipt behind it
        # (the retire is overdue), `false` when every row was already
        # settled OR was covered by an executor receipt, `null` when the
        # verification itself could not be performed.
        "kv_retire_overdue": (None if post_err else bool(overdue)),
        "kv_retire_overdue_keys": overdue,
        # (S1, 2026-12-28) WHICH the post-close verification found —
        # `executor-receipted` when a --kv-receipt covered the still-active
        # census rows (the static census cannot see the executor's
        # committed jsonb_set; receipted rows are RECONCILED, never
        # overdue), `pending-executor` when rows are still active with NO
        # receipt (the retire is OVERDUE), `settled` when nothing is still
        # active, and `unverified` when the census re-read itself failed.
        # THE SAME TOKEN the `wt-stage-close:` line carries (`kv-leg`) —
        # resolved ONCE above and written twice: one verdict, two surfaces,
        # never a second notion that could drift from the line.
        "kv_retire_verification": kv_verification,
        "kv_retire_reconciled_keys": reconciled,
        "ownership_leg": ownership_leg,
        "ownership_leg_receipt": ownership_leg,
        "s2o3": fresh.get("s2o3") or {
            "established": False,
            "reason": "s2o3-not-consulted",
            "guard": None,
            "detail": {},
        },
        # (v0.33.6 item-2a) the close receipt's script dict gains `mode`:
        # the dict shape is otherwise UNCHANGED (path + sha256, computed by
        # the attestation capture) — the mode key marks the RECORD KIND so
        # an attach-receipt (mode: "attach") is never mistaken for a close.
        "script": {**(attestation.get("script") or {}), "mode": "close"},
    }
    try:
        with open(os.path.join(out_dir, "close-receipt.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(record, fh, indent=2)
    except Exception as exc:
        sys.stderr.write(
            f"close-record-unwritable: {out_dir} "
            f"reason={_spacefree(str(exc))}\n")
    return 0


#: THE ATTACH-MODE LEG VOCABULARY — the SAME tokens the close path emits
#: (`close_ownership_leg_token`): exactly ``S2-O2``, or an
#: ``S2-O3(owner=…,registry=…)`` token whose owner is EXACTLY 8 chars or
#: the literal ``unknown`` (the emitter's own no-owner stand-in) and whose
#: registry EQUALS the receipt's path.  Anything else is malformed.
_ATTACH_S2O3_RE = re.compile(r"S2-O3\(owner=([^,)]+),registry=(.+)\)")


def validate_ownership_leg_token(token, path):
    """THE ATTACH MODE's leg VALIDATION — fail closed; None on any invalid
    token.

    The leg is an OPERATOR ASSERTION (the executor cannot read another
    lane's partition), so the receipt LABELS it — but a token the close
    emitter could never have produced is not even an assertion: it is
    noise, and it refuses.  ``owner=unknown`` IS accepted: the emitter
    itself produces it for a creator-gone close whose owner could not be
    resolved (``owner[:8] or 'unknown'``).
    """
    token = str(token or "").strip()
    if not token:
        return None
    if token == "S2-O2":
        return token
    m = _ATTACH_S2O3_RE.fullmatch(token)
    if not m:
        return None
    owner, registry = m.group(1), m.group(2)
    if owner != "unknown" and len(owner) != 8:
        return None
    if registry != path:
        return None
    return token


def attach_script_record():
    """THE ATTACH RECEIPT's ``script`` dict — computed by the RUNNING
    script, never operator input; ``mode`` marks the record kind."""
    script_path = os.path.join(script_dir, "retire_stage_trees.sh")
    try:
        with open(script_path, "rb") as fh:
            script_sha = hashlib.sha256(fh.read()).hexdigest()
    except Exception:
        script_sha = None
    return {"path": script_path, "sha256": script_sha, "mode": "attach"}


def attach_mode():
    """THE RECEIPT-ATTACH MODE (`--attach-receipt <path>`) — returns rc.

    THE DEFECT IT EXISTS FOR: once a stage tree is de-registered, `--close`
    REFUSES it (guard=S2 reason=registry-attribution-absent) long before its
    receipt write, and `--kv-receipt` alone is a silent no-op — so a tree
    removed by ANOTHER lane, or whose close was interrupted, leaves NO
    machine receipt: the executor-read ownership leg and the KV-retire
    evidence are lost.  This mode writes that missing evidence as a
    DISTINCT RECORD KIND:

      * the file is `attach-receipt.json` — NEVER `close-receipt.json` —
        in the SAME evidence-dir family, its own name;
      * the stdout token is `wt-stage-attach:` — never `wt-stage-close:`
        (the house refusal token stays reserved for refusals);
      * `record_kind: "attach-receipt"`, `rc: null`, `closed_at: null`,
        `registry: {before: null, after: null}` — the mode removes NOTHING,
        so it claims NO registry count and NO close;
      * every operator-supplied value (the claim-row key/id, the ownership
        leg, --version, --git-head) is an ASSERTION, labelled as such —
        never provenance;
      * the receipt is ANCHORED to at least one artefact the mode verified
        ITSELF (realpath + sha256 computed by the mode): the close
        evidence's own files under `<evidence-dir>/<tree-basename>/` and/or
        the release manifest for `--version`; a claimed-but-absent artefact
        REFUSES;
      * `build_identity` is called `build_identity(tag, {})` — an empty
        sidecar set always yields UNPROVEN; an operator-supplied hash is
        NEVER fed to it;
      * the mode NEVER removes a tree, NEVER runs `git worktree remove` /
        `prune`, NEVER touches the live payload (no `releases/**` write,
        no `.env` write, NO DB write), NEVER runs the KV verb (the shape-B
        statement is recorded for the executor, never executed) and NEVER
        opens the `--close` path.  It writes ONLY under the evidence dir.

    0 = the attach receipt was written (the attach line is on stdout);
    4 = a refusal (the house refusal line is on stdout, NOTHING written).
    """
    target = attach_receipt
    base = os.path.basename(os.path.realpath(target).rstrip("/"))
    if not base:
        emit_close_refuse(target or "-", "S2", "attach-path-missing")
        return 4
    # ── THE OWNERSHIP LEG — an explicit input, VALIDATED before anything
    #    is written; an empty, unknown or malformed token is a REFUSAL and
    #    NOTHING is written.
    leg = validate_ownership_leg_token(ownership_leg_arg, target)
    if leg is None:
        reason = ("ownership-leg-undetermined"
                  if not str(ownership_leg_arg or "").strip()
                  else "ownership-leg-malformed")
        emit_close_refuse(target, "S2", reason)
        sys.stderr.write(
            f"REFUSE({reason}) {target} reason=the attach receipt's "
            "ownership leg must be exactly S2-O2, or "
            "S2-O3(owner=<8 chars|unknown>,registry=<path>) with registry "
            "equal to the receipt's path — the operator-asserted token is "
            "recorded verbatim, never repaired\n")
        return 4
    # ── THE CLAIM ROW — key and id are a PAIR (a kv action carries the
    #    RESOLVED id; the key alone is not an action), and a kv action
    #    REQUIRES the executor's receipt.  The status follows the house
    #    rule (`executor-receipted` when a repair receipt is supplied,
    #    else `pending-executor`) — but the no-receipt branch is refused
    #    here, so `pending-executor` is unreachable on this path.
    key, row_id = claim_row_key, claim_row_id
    if bool(key) != bool(row_id):
        reason = ("claim-row-id-missing" if not row_id
                  else "claim-row-key-missing")
        emit_close_refuse(target, "S2", reason)
        sys.stderr.write(
            f"REFUSE({reason}) {target} reason=a kv action carries BOTH "
            "the wt.claim.* meta_key and the RESOLVED "
            "shared_context_metadata id — the executor cannot read "
            "another lane's partition, so the id is an input, never a "
            "lookup\n")
        return 4
    if key and not kv_receipt:
        emit_close_refuse(target, "S2", "kv-receipt-required")
        sys.stderr.write(
            f"REFUSE(kv-receipt-required) {target} reason=a kv action is "
            "recorded only with the executor's receipt (--kv-receipt "
            "TOKEN) — the same rule the close path applies\n")
        return 4
    # ── THE UNFABRICATABLE ANCHOR — at least one artefact THIS mode
    #    verified itself (realpath + sha256 computed here, never operator
    #    input); a CLAIMED-but-absent artefact refuses.
    evidence = evidence_dir_arg or os.path.join(
        install_root, "data", "evidence",
        "stage-tree-close-" + datetime.now(timezone.utc).strftime("%Y%m%d"))
    out_dir = os.path.join(evidence, base)
    anchors = []
    attestation_path = None
    for name, kind in (("close-receipt.json", "close-receipt"),
                       ("s6-attestation.json", "s6-attestation")):
        cand = os.path.join(out_dir, name)
        if not os.path.isfile(cand):
            continue
        try:
            with open(cand, "rb") as fh:
                sha = hashlib.sha256(fh.read()).hexdigest()
        except Exception:
            sha = None
        anchors.append({"kind": kind, "name": name, "path": cand,
                        "realpath": os.path.realpath(cand), "sha256": sha})
        if kind == "s6-attestation":
            attestation_path = cand
    tag = None
    if attach_version:
        tag = "v" + (attach_version[1:]
                     if attach_version.startswith("v") else attach_version)
        manifest = os.path.join(install_root, "releases", tag,
                                "manifest.json")
        if not os.path.isfile(manifest):
            emit_close_refuse(target, "S6", "anchor-manifest-absent")
            sys.stderr.write(
                f"REFUSE(anchor-manifest-absent) {target} "
                f"reason=the claimed --version {attach_version} names NO "
                f"release manifest at {manifest} — a claimed-but-absent "
                "artefact is never recorded\n")
            return 4
        try:
            with open(manifest, "rb") as fh:
                msha = hashlib.sha256(fh.read()).hexdigest()
        except Exception:
            msha = None
        anchors.append({"kind": "release-manifest", "name": "manifest.json",
                        "path": manifest,
                        "realpath": os.path.realpath(manifest),
                        "sha256": msha})
    if not anchors:
        emit_close_refuse(target, "S6", "anchor-absent")
        sys.stderr.write(
            f"REFUSE(anchor-absent) {target} reason=the attach receipt "
            "must be anchored to at least one artefact the mode verified "
            "itself — the close evidence under "
            "<evidence-dir>/<tree-basename>/ and/or the release manifest "
            "for --version; an unanchored receipt is the false evidence "
            "this mode exists to prevent\n")
        return 4
    # ── THE KV ROW ACTION — recorded, NEVER executed (the executor stays
    #    DB-free; the verb + seat are named so a reader knows the shape of
    #    the execution that did NOT happen here).  The id is RESOLVED, so
    #    the statement is the shape-B UPDATE itself (statement_kind=
    #    retire-update) — never a SELECT+UPDATE concatenation.
    actions = []
    if key:
        actions.append({
            "key": key,
            "partition": None,
            "id": row_id,
            "state_before": None,
            "action": "retire-claim-row",
            "statement": kv_shape_b_statement(key, row_id),
            "statement_kind": "retire-update",
            "resolution": None,
            "followup_statement": None,
            "executor": KV_RETIRE_VERB,
            "seat": KV_RETIRE_SEAT,
            "status": ("executor-receipted" if kv_receipt
                       else "pending-executor"),
            "gates": list(KV_RETIRE_GATES),
            "receipt": kv_receipt or None,
            "source": "operator-asserted",
        })
    head = attach_git_head or None
    record = {
        "schema": "stage-close-receipt-v1",
        "record_kind": "attach-receipt",
        "closed_at": None,
        "rc": None,
        "path": target,
        "tree_realpath": os.path.realpath(target).rstrip("/"),
        "version": attach_version or None,
        "tag": tag,
        "tip": head[:8] if head else None,
        "git_head": head,
        "git_dirty": None,
        "dirty_paths": None,
        "build_at": None,
        "build_tool": None,
        "binary_sha256": None,
        "fe_sha256": None,
        "rb_source": None,
        "build_identity": build_identity(tag, {}),
        "registry": {"before": None, "after": None},
        "attestation": attestation_path,
        "evidence_dir": evidence,
        "anchors": anchors,
        "kv_actions": actions,
        "kv_receipt": kv_receipt or None,
        "kv_retire_verification": "unverified",
        "kv_retire_overdue": None,
        "kv_retire_overdue_keys": [],
        "kv_retire_reconciled_keys": [],
        "ownership_leg": leg,
        "ownership_leg_receipt": leg,
        "ownership_leg_source": "operator-asserted",
        "claim_row": ({"key": key, "id": row_id,
                       "source": "operator-asserted"} if key else None),
        "s2o3": {
            "established": False,
            "reason": "s2o3-not-consulted",
            "guard": None,
            "detail": {},
        },
        "operator_asserted": [name for name, value in (
            ("claim_row.key", key),
            ("claim_row.id", row_id),
            ("ownership_leg", leg),
            ("version", attach_version),
            ("git_head", attach_git_head),
        ) if value],
        "script": attach_script_record(),
    }
    try:
        os.makedirs(out_dir, exist_ok=True)
        tmp_path = os.path.join(out_dir, "attach-receipt.json.tmp")
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(record, fh, indent=2)
        os.replace(tmp_path, os.path.join(out_dir, "attach-receipt.json"))
    except Exception as exc:
        sys.stderr.write(
            f"attach-record-unwritable: {out_dir} "
            f"reason={_spacefree(str(exc))}\n")
        emit_close_refuse(target, "S6", "attach-record-unwritable")
        return 4
    emit_close_line(
        "wt-stage-attach: "
        + " ".join(f"{k}={v}" for k, v in [
            ("path", target),
            ("record_kind", "attach-receipt"),
            ("version", attach_version or "-"),
            ("tag", tag or "-"),
            ("git_head", head or "-"),
            ("rc", "null"),
            ("registry", "before:null,after:null"),
            ("build-identity", "UNPROVEN"),
            ("ownership-leg", leg),
            ("claim-row", key or "-"),
            ("claim-row-id", row_id or "-"),
            ("kv-receipt", kv_receipt or "-"),
            ("anchors", str(len(anchors))),
            ("evidence", evidence),
        ]))
    return 0


#: THE ATTACH PATH dispatches BEFORE the close path: the attach mode writes
#: evidence for an ALREADY-GONE tree and NEVER opens the close path.
if attach_receipt:
    sys.exit(attach_mode())

if close_path:
    sys.exit(close_mode())

ctx, candidates = full_pass()
keep = [c for c in candidates if c["verdict"] == "KEEP"]
refuse = [c for c in candidates if c["verdict"] == "REFUSE"]
retire = [c for c in candidates if c["verdict"] == "RETIRE"]


def fmt(c):
    if c["held_state"] == "yes":
        held_disp = "yes:" + ",".join(map(str, c["held_pids"]))
    else:
        held_disp = c["held_state"]
    line = (f"{c['verdict']:<6} {c['path']} role={c['role'] or '-'} "
            f"tag={c['tag'] or '-'} head={c['head']} "
            f"dirty={c['dirty']} unpushed={c['unpushed'] if c['unpushed'] is not None else 'unknown'} "
            f"held={held_disp} "
            # F3: the occupancy VERDICT is the stable token on stdout; its
            # REASON (pid/fd-bearing, volatile) goes to STDERR below.
            f"occupancy={c['occupancy']} "
            f"d4={'elsewhere' if c['d4_elsewhere'] else 'nowhere-else'} "
            f"ownership={c['ownership']} "
            # (N2, 2026-12-28) THE OWNERSHIP-LEG TOKEN IS THE RECEIPT
            # VOCABULARY — the SAME token a close of this tree would name:
            # `S2-O2` when the ownership gate cleared on an owner-bearing
            # row (DEAD lane), `S2-O3(owner=…,registry=…)` when the
            # creator-gone leg established it, and `-` ONLY when no leg was
            # established.  The raw internal leg record
            # (`s2o3-creator-gone`) is no longer a THIRD vocabulary.
            f"ownership-leg={close_ownership_leg_token(c, c['path']) or '-'} "
            f"owner={ (c.get('owner_instance') or '-')[:8] if c.get('owner_instance') else '-' }:"
            f"{ c.get('owner_status') or '-' }:"
            f"{ c.get('liveness_source') or '-' }"
            + (f"@{c.get('liveness_read_at')}" if c.get('liveness_read_at') else "")
            + " "
            f"reasons={','.join(c['reasons']) or '-'}")
    proof = c.get("retire_proof")
    if proof:
        # THE D7 PAYLOAD, on the RETIRE line itself: the proving promote
        # EVENT (name + successor tag + ts), the journal SOURCE FILE, and
        # the git ancestry (full HEAD sha + tag).  All facts are journal/
        # registry reads — stable across runs (byte-identity leg).
        line += (f" retire-proof=successor={proof.get('successor') or '-'}"
                 f";event={proof.get('event') or '-'}"
                 f";ts={proof.get('ts') or '-'}"
                 f";source={proof.get('source_file') or '-'}"
                 f";head={proof.get('head') or '-'}"
                 f";tag={proof.get('tag') or '-'}"
                 f";census={c.get('census_state') or '-'}")
    return line


# ── census DISPLAY: stdout carries STABLE classification tokens; the
# VOLATILE numbers (proc inspected/of/unreadable) go to STDERR — two runs
# over the same input print byte-identical stdout (D7 leg d/e).
if ctx.proc_state == "unavailable":
    proc_disp = f"unavailable({ctx.proc_err})"
elif ctx.proc_state == "partial":
    proc_disp = "partial"
else:
    proc_disp = "complete"
if ctx.census_rows is None:
    census_disp = f"unavailable({ctx.census_err})"
elif ctx.census_complete:
    census_disp = (f"complete(rows={len(ctx.census_rows)},"
                   f"skipped={ctx.census_skipped},scope=whole-table)")
elif ctx.census_skipped:
    census_disp = (f"incomplete(unparsed-rows={ctx.census_skipped}"
                   f"/of={len(ctx.census_rows)})")
else:
    census_disp = "incomplete(empty-read)"

# stderr telemetry (never stdout): the volatile counters + the journal
# archive scan's own loud record.
proc_detail = (f"proc-census telemetry: state={ctx.proc_state} "
               f"inspected={ctx.proc_inspected} of={ctx.proc_present} "
               f"unreadable={len(ctx.proc_unreadable)}"
               + (f" error={ctx.proc_err}" if ctx.proc_err else ""))
archive_note = (f"journal-archives: fragments={len(ctx.fragments)} "
                f"promoted-known={len(ctx.promoted)} "
                f"errors={';'.join(ctx.archive_errors) or 'none'}")
sys.stderr.write(proc_detail + "\n")
sys.stderr.write(f"occupancy-census telemetry: {ctx.occupancy_telemetry()}\n")
# THE PRIVILEGED LSOF LEG's telemetry (FACT 3) — BOTH legs' story on STDERR:
# the capture's state, pid/name counts, its measured per-pass cost, and the
# abstention reason when the leg did not run (a test seam).  stdout keeps
# only the stable classification tokens (byte-identity leg, D7 leg d/e).
sys.stderr.write(f"lsof-census telemetry: {ctx.lsof_telemetry()}\n")
sys.stderr.write(f"pid-probe telemetry: {ctx.pid_probe_telemetry()}\n")
sys.stderr.write(archive_note + "\n")

if json_mode:
    print(json.dumps({
        "current": current, "rollback": rollback,
        "staged": sorted(ctx.staged_effective), "staged_source": ctx.staged_source,
        "staged_journal": ctx.staged_journal, "promoted_journal": ctx.promoted,
        "release_journal": {"present": ctx.state is not None, "error": ctx.state_err},
        "proc_census": {"complete": ctx.proc_complete,
                        "state": ctx.proc_state,
                        "inspected": ctx.proc_inspected,
                        "present": ctx.proc_present,
                        "unreadable": len(ctx.proc_unreadable),
                        "error": ctx.proc_err},
        "ownership_census": {"source": census_arg or None,
                             "complete": ctx.census_complete,
                             "rows": (len(ctx.census_rows)
                                      if ctx.census_rows is not None else None),
                             "skipped": ctx.census_skipped,
                             "error": ctx.census_err,
                             "sha256": ctx.census_sha256,
                             "read_at": ctx.census_read_at,
                             "context_keys": ctx.census_context_keys_count,
                             "ambiguous_keys": ctx.census_ambiguous_keys},
        "instance_status": {"source": (ctx.instance_status_info or {}).get("source"),
                            "sha256": (ctx.instance_status_info or {}).get("sha256"),
                            "read_at": (ctx.instance_status_info or {}).get("read_at"),
                            "count": (ctx.instance_status_info or {}).get("count", 0),
                            "error": ctx.instance_status_err},
        "ownership_vocabulary": {"imported": VOCAB_OK, "error": VOCAB_ERR},
        "apply": apply_mode,
        "keep": keep, "refuse": refuse, "retire": retire,
    }, indent=2))
else:
    print(f"current={current or '-'} rollback={rollback or '-'} "
          f"staged={','.join(sorted(ctx.staged_effective)) or '-'} "
          f"staged-source={ctx.staged_source} apply={apply_mode} "
          f"candidates={len(candidates)} keep={len(keep)} refuse={len(refuse)} "
          f"retire={len(retire)}")
    if ctx.instance_status_err:
        instance_disp = f"unavailable({ctx.instance_status_err})"
    elif ctx.instance_liveness is None and not instance_status_arg:
        instance_disp = "none"
    elif ctx.instance_liveness is None:
        instance_disp = "unavailable(instance-status-empty-read)"
    else:
        instance_disp = f"complete(count={len(ctx.instance_liveness.statuses)})"
    print(f"proc-census={proc_disp} ownership-census={census_disp} "
          f"instance-status={instance_disp} "
          f"ownership-vocabulary={'canonical-import' if VOCAB_OK else 'unavailable'}")
    for c in keep + refuse + retire:
        # F3 (reviewer 2026-12-16, MAJOR): the occupancy REASON carries live
        # pids and fd numbers — it is VOLATILE, so in TEXT mode it goes to
        # STDERR and stdout keeps only the stable `occupancy=<verdict>`
        # token (D7 leg d/e: two runs over the same input print
        # byte-identical stdout).  --json keeps occupancy / occupancy_reason
        # / occupancy_pids INSIDE the payload BY DESIGN.
        sys.stderr.write(
            f"occupancy-detail: {c['path']} occupancy={c['occupancy']} "
            f"reason={c['occupancy_reason']}\n")
        # THE S2-O3 CREATOR-GONE LEG's house refusal line (2026-12-27): the
        # close-gate vocabulary, on STDERR — the DEFAULT dry-run's stdout
        # contract is unchanged (the refusal token also rides the candidate's
        # `reasons=` field as `s2o3-refuse(<guard>:<reason>)`).
        _s2o3 = c.get("s2o3")
        if _s2o3 and not _s2o3.get("established") and _s2o3.get("reason"):
            sys.stderr.write(
                f"wt-stage-refuse: path={c['path']} guard={_s2o3['guard']} "
                f"reason={_s2o3['reason']}\n")
        print(fmt(c))

# ── S6 DRY-RUN PREVIEW (2026-12-21) ──────────────────────────────────────────
# With an EXPLICIT --evidence-dir a dry run writes the SAME record the apply
# would write (apply=False) for every RETIRE candidate whose S6 receipt is
# absent, and emits an `s6-attestation-preview:` line on STDERR.  NO default
# derivation in a dry run: without an explicit dir a dry run writes NOTHING
# (the real-inventory canary is a real dry-run with no evidence dir and must
# stay read-only).  Stdout stays BYTE-IDENTICAL with vs without the flag —
# everything here goes to STDERR, and a write failure NEVER changes rc.
if not apply_mode and evidence_dir_arg:
    for c in retire:
        rs = receipt_status(c.get("tag"))
        if rs["status"] != "absent":
            continue
        full_head = ((c.get("retire_proof") or {}).get("head")
                     or git("rev-parse", "HEAD", cwd=c["path"], check=False))
        try:
            rec = capture_s6_attestation(c["path"], c.get("tag"), full_head,
                                         evidence_dir_arg)
        except Exception as e:
            sys.stderr.write(
                f"s6-attestation-preview-failed: {c['path']} "
                f"reason={_spacefree(str(e))}\n")
            continue
        sys.stderr.write(
            f"s6-attestation-preview: {c['path']} "
            f"receipt=absent:{rs['reason']} "
            f"be={rec['sidecars']['be']['status']} "
            f"fe={rec['sidecars']['fe']['status']} "
            f"-> {rec['attestation_path']}\n")

if apply_mode:
    rc = 0
    removed = 0
    for c in retire:
        # FULL FRESH RE-DECISION immediately before acting: roles, journal,
        # both censuses and all four axes are re-read.  Only a tree the fresh
        # pass still says RETIRE about may be removed.
        fresh_ctx = Ctx()
        fresh = None
        for b in enumerate_blocks():
            if os.path.realpath(b.get("path", "")) == os.path.realpath(c["path"]):
                fresh = evaluate_tree(b, fresh_ctx)
                break
        if fresh is None or fresh["verdict"] != "RETIRE":
            why = "unregistered" if fresh is None else fresh["verdict"]
            frs = ",".join(fresh["reasons"]) if fresh else "-"
            print(f"REFUSE(now-{why}) {c['path']} reasons={frs}", file=sys.stderr)
            rc = 4
            continue
        # ── THE PER-REMOVAL OCCUPANCY GATE (FACT 2, M6 ADDENDUM) ───────────
        # evaluate_tree is PERMISSIVE on occupancy (FACT 2), so a fresh RETIRE
        # verdict says nothing about holders yet.  THIS gate is the refusal:
        # between the fresh re-decision and the removal subprocess, ONLY in
        # --apply, the tree is removed ONLY when THIS tree's per-removal
        # occupancy — the fresh pass's OWN census (the privileged lsof leg
        # PRIMARY + the uid-scoped /proc leg FALLBACK, merged STRICTLY; ONE
        # cached capture per pass, so the gate pays nothing extra) — is
        # COMPLETE and HOLDER-FREE.  Otherwise:
        #     REFUSE(now-occupancy-unknown) <path> reason=<detail>
        # on STDERR, rc=4, and the tree is NEVER removed.  The `now-` marks
        # the fresh re-decision at the moment of removal; the token is
        # DISTINCT from the dry-run `occupancy=<verdict>` classification.
        # The reason is SPACE-FREE (F2 sanitisation) and says whether the
        # gate refused because the census was HELD or UNKNOWN.
        gate = fresh_ctx.occupancy_merged(
            os.path.realpath(c["path"]).rstrip("/"))
        if gate.verdict != OCCUPANCY_NOT_HELD:
            if gate.verdict == OCCUPANCY_HELD:
                detail = "held:" + _spacefree(gate.reason)
            elif gate.verdict == OCCUPANCY_UNKNOWN:
                detail = "unknown:" + _spacefree(gate.reason)
            else:
                # An UNRECOGNISED verdict is never a clearance (house rule).
                detail = "unknown:unrecognised-verdict:" + _spacefree(gate.verdict)
            print(f"REFUSE(now-occupancy-unknown) {c['path']} reason={detail}",
                  file=sys.stderr)
            rc = 4
            continue
        # ── S6 PRE-APPLY ATTESTATION CAPTURE (2026-12-21, anomaly 08a7b310) ─
        # The ORDER IS LOAD-BEARING: the capture happens HERE — immediately
        # after the per-removal occupancy gate clears and BEFORE the `git
        # worktree remove` subprocess — because retention evicts the receipt
        # (`releases/<ver>/manifest.json`) INSIDE the promote window and the
        # sidecars DIE WITH THE TREE: after the removal the
        # artifact_sha256 / build_at / build_tool / git_head facts are
        # unrecoverable (r3 hit 4 trees, r4 hit 1).  A receipt-PRESENT tree
        # is untouched (no capture, no output — unchanged behaviour); a
        # receipt-ABSENT tree is captured first; a MISSING sidecar is
        # recorded `absent` and never blocks; an UNWRITABLE attestation is
        # FAIL-CLOSED: REFUSE(now-attestation-unwritable), rc=4, and NOTHING
        # is removed for that tree.
        rs = receipt_status(fresh.get("tag"))
        if rs["status"] == "absent":
            ev = evidence_dir_arg or os.path.join(
                install_root, "data", "evidence",
                "stage-tree-retire-"
                + datetime.now(timezone.utc).strftime("%Y%m%d"))
            full_head = ((fresh.get("retire_proof") or {}).get("head")
                         or git("rev-parse", "HEAD", cwd=c["path"],
                                check=False))
            try:
                rec = capture_s6_attestation(c["path"], fresh.get("tag"),
                                             full_head, ev)
            except Exception as e:
                print(f"REFUSE(now-attestation-unwritable) {c['path']} "
                      f"reason={_spacefree(str(e))}", file=sys.stderr)
                rc = 4
                continue   # remove NOTHING for this tree
            sys.stderr.write(
                f"s6-attestation: {c['path']} "
                f"receipt=absent:{rs['reason']} "
                f"be={rec['sidecars']['be']['status']} "
                f"fe={rec['sidecars']['fe']['status']} "
                f"-> {rec['attestation_path']}\n")
        print(f"removing: git worktree remove {c['path']}")
        r = subprocess.run(["git", "-C", repo, "worktree", "remove", c["path"]],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print(f"FAILED removing {c['path']}: {r.stderr.strip()}", file=sys.stderr)
            rc = 5
        else:
            print(f"removed {c['path']}")
            removed += 1
    print(f"applied: removed={removed} keep={len(keep)} refuse={len(refuse)}")
    sys.exit(rc)
PYEOF
