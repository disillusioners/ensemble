# FINALIZE-RUNBOOK — the four procedural steps the envelope never defined

**Companion to `README.md`, `investigation.md`, `decisions.md`, `history-check.md` (same
directory).** The envelope names what must happen ("a finalize binds a real commit AND a real
digest at that commit") but never **how**. Four procedural steps were left undefined. This file
names each one with the evidence that resolves it. Nothing here is a silent pick.

**Why this file exists.** The finalize was executed on 2026-12-04 and the *next* reader inherits
four questions the envelope never answers: which commit was the anchor and why that one; what
exactly gets written and how it is guarded; which tokens in the message are values and which are
not; and who was authorized to do it. Each section below answers one, with the command and its
output.

---

## 0. READER ORIENTATION — where this plan home lives, and why a fresh reader cannot find it

**Short answer: it lives in the git object store, not in any working tree a fresh reader opens.**

The plan home `.agents/shared/planning/disk-cleanup-fence/` is **tracked in the repository** and
reachable from `origin/latest` and from `release/v0.32.16`. It is **absent from every release
payload** in `/home/nea/agents-ensemble/releases/*` (those trees ship **no `.agents/` directory at
all**), so the live install cannot show it. And it is **absent from the canonical checkout's
working tree** `/home/nea/ensemble-src` because that checkout is **detached at `bf4bfde6e`**, a
commit that **predates** `4bf02c122` (the commit that added the plan home).

### The commands, and what they returned

```bash
# (a) WHERE IT LIVES — in the object store
#
# CENSUS AS OF THE PRE-MERGE TIP d9db17884 (2026-12-04T13:28:58+00:00) — the tip the finalize
# lane based on, and the tree that census was taken from: FOUR files, the plan home as it stood
# BEFORE FINALIZE-RUNBOOK.md existed.
$ git ls-tree -r --name-only d9db17884 -- .agents/shared/planning/disk-cleanup-fence/
.agents/shared/planning/disk-cleanup-fence/README.md
.agents/shared/planning/disk-cleanup-fence/decisions.md
.agents/shared/planning/disk-cleanup-fence/history-check.md
.agents/shared/planning/disk-cleanup-fence/investigation.md

# THE SAME CENSUS TODAY: origin/latest = 5f5bbcd89 (2026-12-04T21:37:57+00:00) carries FIVE —
# the four above PLUS FINALIZE-RUNBOOK.md itself, added by d9ca5e85b and merged to latest AFTER
# the finalize lane's tree was captured. The four-file listing above is therefore a true
# statement about d9db17884 and a FALSE statement about origin/latest today.
$ git ls-tree -r --name-only origin/latest -- .agents/shared/planning/disk-cleanup-fence/
.agents/shared/planning/disk-cleanup-fence/FINALIZE-RUNBOOK.md
.agents/shared/planning/disk-cleanup-fence/README.md
.agents/shared/planning/disk-cleanup-fence/decisions.md
.agents/shared/planning/disk-cleanup-fence/history-check.md
.agents/shared/planning/disk-cleanup-fence/investigation.md

# release/v0.32.16 = b5aee07e1 (2026-12-04T19:46:36+00:00) still carries FOUR: that release
# branch was cut before the runbook merge, so the runbook is on latest but not on the release.
$ git ls-tree -r --name-only release/v0.32.16 -- .agents/shared/planning/disk-cleanup-fence/
<same four files as d9db17884 — README.md, decisions.md, history-check.md, investigation.md>

$ git log -1 --format='%H %P %cI %s' 4bf02c122
4bf02c122a901333321b704fd7abe1b8ebcfac0b 0e71e66a4ccf519e5cade949cc9a2dcb4635a258 2026-12-02T02:56:38+00:00
docs(disk-cleanup-fence): plan home for the weekly disk-sweep ceremony envelope (docs-only)

# (b) WHY A FRESH READER CANNOT FIND IT — the canonical checkout predates it
$ git -C /home/nea/ensemble-src rev-parse HEAD
bf4bfde6e720d889bb5dc00dfe9490ceb5dbafc1
$ git -C /home/nea/ensemble-src rev-parse --abbrev-ref HEAD
HEAD          # detached, not a branch
$ git -C /home/nea/ensemble-src ls-tree -r --name-only bf4bfde6e -- .agents/shared/planning/disk-cleanup-fence/
<no output — the path is absent from that tree>
$ git merge-base --is-ancestor 4bf02c122 bf4bfde6e && echo YES || echo NO
NO            # the plan home's introducing commit is NOT in the canonical checkout's history

# (c) AND THE LIVE INSTALL CANNOT SHOW IT — releases ship no .agents at all
$ readlink -f /home/nea/agents-ensemble/current
/home/nea/agents-ensemble/releases/v0.32.15
$ ls -d /home/nea/agents-ensemble/releases/v0.32.15/.agents /home/nea/agents-ensemble/releases/v0.32.16/.agents
ls: cannot access '/home/nea/agents-ensemble/releases/v0.32.15/.agents': No such file or directory
ls: cannot access '/home/nea/agents-ensemble/releases/v0.32.16/.agents': No such file or directory
$ ls -d /home/nea/agents-ensemble/.agents/shared/planning/disk-cleanup-fence
ls: cannot access '/home/nea/agents-ensemble/.agents/shared/planning/disk-cleanup-fence': No such file or directory
```

### Two corrections this orientation settles (both verified, both material)

**CORRECTION 1 — the plan home IS present at local `refs/heads/latest`.** The brief for this
close-out stated the plan home was **ABSENT from stale local latest (`fd4acbaf1`)**. That is
**FALSE**, and it is worth recording so nobody repeats it:

```bash
$ git cat-file -e fd4acbaf1:.agents/shared/planning/disk-cleanup-fence/README.md && echo EXISTS
EXISTS
$ git merge-base --is-ancestor 4bf02c122 fd4acbaf1 && echo YES || echo NO
YES           # the plan home IS in local latest's history
$ git rev-list --count fd4acbaf1..origin/latest
169           # local latest is 169 commits BEHIND origin/latest — stale, but not absent
                # MEASURED 2026-12-04T22:04:13Z against origin/latest = 5f5bbcd89
                # (2026-12-04T21:37:57+00:00). This figure is COMMIT-SCOPED: it is the distance
                # between two named commits, and it changes whenever either end moves.
```
`fd4acbaf1` is `refs/heads/latest`'s tip. **As of `origin/latest` = `5f5bbcd89`
(2026-12-04T21:37:57+00:00), measured 2026-12-04T22:04:13Z**, it is **169 commits behind
`origin/latest`** — a **commit-scoped** distance between two named commits, which changes
whenever either end moves. It is **checked out by no worktree**, so no directory on disk shows
it — which is why it *feels* absent — but the plan home **is** in its tree. A reader who
cannot find the directory should reach for `git ls-tree origin/latest`, or any worktree sitting
at or after `4bf02c122`.

**The worktree figures are MACHINE state, not commit state.** They describe this host's
filesystem at a moment in time; they are **not** scoped to any commit, and a worktree can be
created, moved, or deleted with no commit changing at all. The measured figures
(**2026-12-04T22:04:13Z**, machine state — re-measure before relying on them) were: **57**
worktrees registered with `git worktree list`, of which **50** carried the plan home in their
working tree. Read them as *"on this host, at that moment"* — never as a property of a commit.

**This is not a theoretical caveat; it was observed moving under this lane's own hands.** The
same command returned **56** worktrees (49 carrying) at **2026-12-04T21:58:57Z** and **57**
(50 carrying) at **2026-12-04T22:04:13Z** — five minutes and sixteen seconds apart, with
**no commit in between** (the commit-scoped figure above, 169, was identical at both instants).
That is the distinction in one measurement: the commit-scoped number is stable while the
commit moves, and the machine-scoped number drifts on its own. Any sentence that presents a
worktree count without an as-of timestamp is asserting a fact that was already false by the
time it was written.

**CORRECTION 2 — the merge that carried the plan home onto `origin/latest` was NOT
`8406f494`.** `8406f49474b73a7ae030fd81eb1a0a24aa45e0e4` (parents `c23c28ca` + `82c00c38`) is the
**MERGE_SHA anchor for the fence blob**, and its tree **does carry** the plan home — but it did
**not introduce** it. The plan home entered `origin/latest`'s first-parent chain two days
earlier, through merge `7d8161262`:

```bash
$ git log -1 --format='%H %P %cI %s' 7d8161262
7d8161262615b49c1baf4083973b01315180c8d7 918edae87e5eadca46639c0d4fdb8d31887f23fd 4250b3849507acc3dc5bf0beeafdf58a10a37bdc 2026-12-02T08:56:54+00:00
merge(origin/latest): upgrade-journal tear-proof Phase A
$ git diff --stat 7d8161262^1 7d8161262 -- .agents/shared/planning/disk-cleanup-fence/
 .../README.md      |  98 ++++++++
 .../decisions.md   | 226 ++++++++++++++++++
 .../history-check.md | 184 ++++++++++++++
 .../investigation.md | 264 +++++++++++++++++++++
 4 files changed, 772 insertions(+)
$ git diff --stat 8406f49474b73a7ae030fd81eb1a0a24aa45e0e4^1 8406f49474b73a7ae030fd81eb1a0a24aa45e0e4 -- .agents/shared/planning/disk-cleanup-fence/
<empty — 8406f494 did NOT change the plan home; it merely carries it>
```
The distinction matters because the anchor's job (§1) is to carry **the fence blob**, and that is
what `8406f494` uniquely does — it is not the merge that brought the *reasoning* into the tree.

---

## 1. STEP 1 — THE MERGE-SELECTION TIE-BREAK: which commit is the anchor, and why

**The rule the envelope states (leg L1, `decisions.md` D1):**

```
MERGE_SHA = the commit on origin/latest whose tree carries the fence blob
VERIFY:   git cat-file -t <sha>                    -> must print "commit"
          git cat-file -e <sha>:scripts/maintenance/disk_sweep_fence.sh
                                                   -> must exit 0
```

**As stated, the rule is NOT unique.** Verified by enumerating every commit reachable from
`origin/latest` whose tree carries the fence blob:

```bash
# 83 commits reachable from origin/latest carry the blob at the pinned digest
#   24 of those 83 are merges (2+ parents)
#   25 of those 83 sit on origin/latest's FIRST-PARENT chain
#   14 of those 25 are first-parent commits that are merges
$ git rev-list origin/latest | <per-commit blob sha256 filter> | wc -l
83
```
"A commit on `origin/latest` whose tree carries the fence blob" therefore names **83** commits.
A tie-break is required, and the one that resolves it is:

> **TIE-BREAK. Take the NEWEST merge commit on `origin/latest`'s FIRST-PARENT chain whose tree
> carries the fence blob — by commit date, walking the chain reverse-chronologically.**

```bash
$ git rev-list --first-parent --merges origin/latest | head -1 | xargs -I{} \
    sh -c 'git show {}:scripts/maintenance/disk_sweep_fence.sh | sha256sum'
01a50e77e8e53b9e9d07d7a2d44c0cd466a31c17f1600e5685f59af5e47858a0  -
$ git log -1 --format='%cI %s' 8406f49474b73a7ae030fd81eb1a0a24aa45e0e4
2026-12-04T10:58:09+00:00 merge(sonic): POK write-gate CHECK+FIX — ...
# the next blob-carrying first-parent merge down the chain is c23c28ca (2026-12-04T09:50:28Z)
```
The walk yields `8406f49474b73a7ae030fd81eb1a0a24aa45e0e4` as the first (newest) blob-carrying
first-parent merge, which is exactly the anchor the envelope binds. **This rule is a selection
discipline recorded at bind time** — re-deriving it later means re-running the same walk at the
same point in history, because a newer merge on the chain supersedes it.

**The load-bearing checks, re-verified against the anchor** (these, not the tie-break, are what
the run actually gates on — the tie-break only documents *why this commit*):

```bash
$ git cat-file -t 8406f49474b73a7ae030fd81eb1a0a24aa45e0e4
commit                                              # L1 check 1: PASSES
$ git cat-file -e 8406f49474b73a7ae030fd81eb1a0a24aa45e0e4:scripts/maintenance/disk_sweep_fence.sh; echo "rc=$?"
rc=0                                                # L1 check 2: PASSES
$ git cat-file -t 8406f49474b73a7ae030fd81eb1a0a24aa45e0e4:scripts/maintenance/disk_sweep_fence.sh
blob                                                # L1 check 3: PASSES (blob, NOT tree)
$ git show 8406f49474b73a7ae030fd81eb1a0a24aa45e0e4:scripts/maintenance/disk_sweep_fence.sh | sha256sum
01a50e77e8e53b9e9d07d7a2d44c0cd466a31c17f1600e5685f59af5e47858a0   # L2: PASSES
$ git show 8406f49474b73a7ae030fd81eb1a0a24aa45e0e4:scripts/maintenance/disk_sweep_fence.sh | wc -c
70672
# corroboration: the anchor's blob is the bytes the live install actually runs
$ sha256sum /home/nea/agents-ensemble/current/scripts/maintenance/disk_sweep_fence.sh
01a50e77e8e53b9e9d07d7a2d44c0cd466a31c17f1600e5685f59af5e47858a0
$ git show 8406f49474b73a7ae030fd81eb1a0a24aa45e0e4:scripts/maintenance/disk_sweep_fence.sh | \
    cmp - /home/nea/agents-ensemble/current/scripts/maintenance/disk_sweep_fence.sh; echo "rc=$?"
rc=0                                                # BYTE-IDENTICAL
```

**The claim the old prose got wrong, and why it matters.** The envelope's pre-flip prose asserted
"no merge carrying this fence exists in this repository (proven by enumerating every merge commit
reachable from --all for the fence path)". That proof enumerated commits that **touch the path**
(`git log --all -- <path>` returns path-*modifying* commits; a merge that merely *carries* the
blob in its tree is not a path-modifier). Enumerating **tree-carriers** instead finds 24 merges,
`8406f494` among them. This is why the flip is required and not cosmetic: the anchor **is** a
merge, and the pre-flip prose asserted the opposite.

---

## 2. STEP 2 — THE WRITE MECHANICS: one guarded UPDATE, one row, one key

**The envelope's prose says only "the finalize binds them"; it never says how.** The mechanics:

1. **Pre-write dump.** Select `config->>'message'` for the target row and write it to a NEW
   `mode 600` file in the evidence directory, mirroring the shape of the prior lane's
   `old-message.txt`. This is the rollback byte-image and the diff baseline.
2. **Verify the preconditions in the dump, not in the DB.** The two value lines must be present
   exactly once, and the stale spans must be present exactly once. If a span appears twice or
   zero times, ABORT — a positional bind on a non-unique target is the failure mode this lane
   exists to prevent.
3. **The write is a single-row guarded UPDATE on ONE jsonb key, config-only.**

```sql
UPDATE source_configs
   SET config = jsonb_set(config, '{message}', to_jsonb(:new_message_text))
 WHERE source_id = '34464b40-d1c1-42c7-9fee-78fed75610a5'
   AND name = 'central-maintenance-weekly-v2'
   AND config->>'message' LIKE '%MERGE_SHA=8406f49474b73a7ae030fd81eb1a0a24aa45e0e4%'
   AND config->>'message' LIKE '%EXPECTED_BLOB_SHA256=01a50e77e8e53b9e9d07d7a2d44c0cd466a31c17f1600e5685f59af5e47858a0%'
;
```

   - **`UPDATE 1` is the only acceptable rowcount.** `0` = the guard did not match (the row moved
     or the values were already changed by another lane) → ABORT, no write, report DEFER.
     `>1` = the guard is under-scoped → ABORT, no write, report DEFER. **Never "trust the
     rowcount and move on".**
   - **`jsonb_set` on the `message` key is config-only and key-surgical.** The row's `config`
     carries 13 keys (`_defer_count`, `_defer_message_id`, `_defer_since`, `agent`,
     `creator_instance_id`, `instance_mode`, `local_time`, `message`, `priority`, `project_id`,
     `recurrence`, `schedule`, `timezone`). Replacing the whole `config` column (as the daemon's
     own `update_source_config` does — its docstring calls it a FULL-REPLACE) would silently
     drop any key added between the read and the write. `jsonb_set` touches only `message` and
     leaves the other 12 keys byte-identical. This is the same lesson the daemon encodes in
     `apply_scheduler_defer_state` ("NEVER a Python read-modify-write") — applied here by writing
     only the one key that changes.
   - **`updated_at` is deliberately NOT written.** There are no user triggers on `source_configs`
     (verified: `pg_trigger` returns 0 user triggers), so the write leaves `updated_at` alone, and
     "only `config.message` changed" becomes provable rather than assumed.
4. **Post-write proof.** Re-select the row; show the two value lines byte-identical to pre-write;
   show the stale spans gone; diff old-vs-new and assert the hunks are ONLY the intended prose
   spans; take a post-write census.
5. **Census.** Mirror the prior lane's census columns
   (`source_id|name|enabled|autostart|status|timezone|sha256(config->>'message')|updated_at`)
   pre- and post-write. **Only the target row's message hash may change, and only by this
   write.** Other rows may churn from live daemon activity — report, do not touch.
   (Note: the prior lane's `scope-pre.tsv`/`scope-post.tsv` hashed `config::text`, the whole
   jsonb, not `config->>'message'` — verified by reproducing `067cdc8d`'s hash under the
   whole-config convention and failing under the message convention. A census that mirrors the
   *column names* but not the *convention* is not comparable to the prior lane's; record both.)

---

## 3. STEP 3 — TOKEN SCOPE + POST-CONDITION: what is a value, what is not

**Only the standalone `MERGE_SHA=` / `EXPECTED_BLOB_SHA256=` lines are values.** In the bound
message those are exactly two lines, and they are the ONLY places in the whole message where the
string `MERGE_SHA=` or `EXPECTED_BLOB_SHA256=` appears with a real value after the `=`:

```
L303  MERGE_SHA=8406f49474b73a7ae030fd81eb1a0a24aa45e0e4
L304  EXPECTED_BLOB_SHA256=01a50e77e8e53b9e9d07d7a2d44c0cd466a31c17f1600e5685f59af5e47858a0
```

**Every other `<PENDING-FINALIZE>` in the message is a COMMAND-TEMPLATE SLOT, not a value.**
Measured counts, by state:

| State | `<PENDING-FINALIZE>` count | Where |
|---|---|---|
| **Pre-bind** (`old-message.txt`, sha256 `c26ec1c7…`) | **11** | the 2 value slots at L303/L304 **plus** 9 template/prose slots |
| **Post-bind, pre-flip** (live row before the prose flip) | **9** | 8 template slots + 1 prose slot at L325 |
| **Post-flip** (what the live row becomes) | **8** | the template slots at L337, L339, L341, L360, L374, L597, L599, L601 |

A command-template slot reads, for example, `git cat-file -t MERGE_SHA=<PENDING-FINALIZE>` — the
slot names which value goes there; it is not an assertion that the value is unresolved. That is
why the count is not itself a signal of boundness: **a global count of `<PENDING-FINALIZE>` will
never reach zero**, and treating the count as the test is the false-clear failure mode in
envelope clothing.

**Bind positionally, never global-replace.** A global replace of the token would rewrite the
command-template slots too — that is the hazard. The two value lines are addressed **by line
position** (L303/L304) and nothing else is touched. Concretely: read the message, splice lines by
index, and assert the two value lines are byte-identical before and after.

**Post-condition (all four must hold, or the write is not landed):**
1. `config->>'message'` at L303/L304 is **byte-identical** to pre-write.
2. The pre-vs-post diff touches **only the intended prose spans** — nothing outside them.
3. The target row is **exactly one row** (`UPDATE 1`).
4. Every other row in the census is unchanged in its message hash (updated_at churn from live
   daemon activity is expected and is not a change this write made).

   **A row can also VANISH, and that is churn too.** The census is a census of a live table, not
   a frozen list: the daemon's `source-gc` lane deletes `source_configs` rows whose
   `source_type='scheduler' AND enabled=false AND status IN (stopped,cancelled)` past the
   retention window. Measured between the flip lane's census (55 rows) and this lane's
   re-measurement (54 rows, 2026-12-04T22:04Z): exactly one row was reaped —
   `6995ada6-8119-46b1-aa1a-7dead486a5ed` (`self-alarm:daoduc-oauth2-soak-patrol`,
   `enabled=false`, `status=stopped`, last touched 2026-11-20T21:12:53Z). That is the daemon's
   GC, not a write of this lane's, and it is **not** a change this lane made. **A row-count
   difference between two censuses is therefore not by itself evidence of a write** — compare
   the rows, and check whether a difference is a hash change, an `updated_at` churn, or a
   deletion with a terminal-row predicate.

**Post-condition 1 is SELF-EVIDENCING FROM THE TREE ALONE — no database required.** The
post-flip message body is archived as a committed artifact beside this file:
**`evidence/post-flip-message-2026-12-04.txt`** (body sha256
`0a8824ed06e13d68584f8c44f52764ac9eeb4c17ec12b2c949983a598ecb05e4`, 59450 bytes, 798 body lines).
To check post-condition 1 without touching `ensemble_prod`:

```bash
$ A=.agents/shared/planning/disk-cleanup-fence/evidence/post-flip-message-2026-12-04.txt
$ D='----- BEGIN VERBATIM MESSAGE BODY (everything below this line is the body, verbatim) -----'
$ python3 -c "import sys,hashlib; t=open(sys.argv[1],encoding='utf-8').read(); b=t.split(sys.argv[2]+chr(10),1)[1]; L=b.split(chr(10)); print(hashlib.sha256(b.encode()).hexdigest()); print(repr(L[302])); print(repr(L[303])); print('UNRESOLVED_PLACEHOLDERS count =', b.count('UNRESOLVED PLACEHOLDERS'))" "$A" "$D"
0a8824ed06e13d68584f8c44f52764ac9eeb4c17ec12b2c949983a598ecb05e4
'MERGE_SHA=8406f49474b73a7ae030fd81eb1a0a24aa45e0e4'
'EXPECTED_BLOB_SHA256=01a50e77e8e53b9e9d07d7a2d44c0cd466a31c17f1600e5685f59af5e47858a0'
UNRESOLVED_PLACEHOLDERS count = 0
```

The same body sha256 is recorded in the flip lane's own census
(`scope-post-fix2-msg.tsv`, target row `34464b40-…`), so the archived bytes, the census hash
and the live row agree — three independent copies, one value.

---

## 4. STEP 4 — AUTHORIZATION AND FENCES

**Authorized by: the DEC-5 close-out commission** (module `fix2-disk-cleanup-docs`, merge slot 2,
after `fix1-ens-db-returning`; worktree `/home/nea/ensemble-src-wt-fix2-disk-docs`, branch
`sonic/fix2-disk-cleanup-docs`, base `d9db17884cb52980af2e072eec854b99a12a7d63`). The commission's
registration is visible in the shared worktree registry as `wt.active.fix2-disk-docs` alongside
the DEC-5 integration worktree `wt.active.dec5-closeout`.

**UNEVIDENCED.** The *commission identity* is evidenced by the registry; the **operator-level
authorization chain behind DEC-5's close-out** is not — this runbook has no record of who
authorized the close-out beyond the commission brief itself, and it does not claim one. A reader
who needs that chain must ask the operator; this file must not be cited as its evidence.

**The fences, each with what it forbids:**

| Fence | Meaning |
|---|---|
| **No bound-value change** | L303/L304 stay byte-identical. The digest is never re-derived and never replaced. |
| **No re-bind** | Nothing in this edit may substitute the bound values into the command-template slots. |
| **No other row** | The UPDATE is guarded to `source_id = 34464b40-…` AND `name = central-maintenance-weekly-v2`; rowcount must be 1. |
| **No promote** | No release stage, no promote ceremony, no tag. |
| **No restart** | The daemon is not restarted; the write is config-only and is picked up on the next fire. |
| **No install-dir mutation** | `/home/nea/agents-ensemble/**` is read-only for this edit — the `.env` is read for connection values and nothing under the install dir is written, moved, or deleted. |

---

## 5. RESIDUALS — what deliberately remains after this edit

- **The 8 command-template slots** at L337, L339, L341, L360, L374, L597, L599, L601 still read
  `MERGE_SHA=<PENDING-FINALIZE>` / `EXPECTED_BLOB_SHA256=<PENDING-FINALIZE>`. **Left as-is by
  instruction** — binding them would be a re-bind, which is fenced. Consequence worth stating
  plainly: a run that executes those command lines *verbatim* will fail, which is fail-CLOSED
  (safe, never dangerous). The run must substitute the bound values from L303/L304 into the
  slots, and that substitution is the runner's job, not this envelope's.
- **L327-L334** ("A PLACEHOLDER MAKES VERIFICATION FAIL CLOSED") — **still true as a conditional**
  ("if MERGE_SHA or EXPECTED_BLOB_SHA256 is still a placeholder at run time"); not stale, not
  touched.
- **L374-L377** — "WHILE THAT VALUE IS UNRESOLVED THIS LEG CANNOT PASS … the digest is bound only
  by a finalize" — the conditional is vacuous now that the value IS resolved, but the sentence
  *states the rule* rather than the current state, and it is fenced by instruction. Reported, not
  touched.
- **L69-L70** — the "STILL OPEN" list's "RE-VERIFY that reference against the FINAL byte sequence
  at finalize" reads as a forward-looking duty; the finalize has since landed. It is a duty list,
  not a boundness claim, so it was not flipped. Reported.
- **The count-free rule** (D2) is honoured: the prose flip introduces no literal expected count.
