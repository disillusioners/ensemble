# Investigation — the disk-sweep ceremony envelope's fence

**WHERE THE FACTS LIVE.** The fence is code — `scripts/maintenance/disk_sweep_fence.sh`, on
`refs/heads/feature/disk-cleanup-skills`. This file is the envelope plan's *forensics*: what the
fence is, what it refuses, how it fails, and **where its guarantee stops**. The fence's blob, the
NEEDS-REVISION verdict, the merge order and the composed cite live in
`.agents/shared/planning/disk-safety/` and are **CITED, not restated** (`README.md` §"ONE-STORE").

> **MEASUREMENT NOTE.** Every commit sha, blob digest, line number and count below was read from
> the repository at the time of writing (`git show`, `git rev-parse`, `sha256sum`, `diff`). Where a
> claim carried into this lane **did not survive the re-measurement**, it is recorded here as a
> **CORRECTION**, with the evidence beside it — not edited out. The house precedent: a wrong claim
> is corrected by a third statement beside it, never by deleting it. Line numbers are cited at
> **`a21c6e2b0`** unless another commit is named.

---

## 1. The fence

**READ-ONLY BY CONSTRUCTION.** The script never deletes, moves, shortens, rewrites, changes modes,
copies, or otherwise modifies any path; it creates no temp files and writes no file; its only
output channels are stdout and stderr. Its only power is **refusal**.

**ASYMMETRIC — and the asymmetry is the contract.** A REFUSAL is safe (exit 4 ⇒ hard stop). A
**FALSE CLEAR** returns exit 0 and the sweep **PROCEEDS**. So every blocker sits in the dangerous
direction, and the fence's default on any doubt is REFUSED, never `FENCE_OK`. The five blockers
named in the header are: an empty repo set; a census failure narrowing the set silently;
whitespace/CR in a candidate path not normalised or refused; a half-normalised root lookup
resolving to "ok"; and the false clear itself.

### 1.1 The three fence versions that matter

| Commit | What it carries (measured) |
|---|---|
| `127af7fc4` | the **FIRST** fence. `MAX_DEPTH=3` (`:407`). The census KV bracket is **CORRECT** — `[^[:space:,}]` (`:720`). **No discovery-independent guard at all**: `_inside_repo_worktree` does not exist in this commit, and the reason token `repo_working_tree` does not exist either (0 occurrences of each). |
| `cbe2304dc` | **adds** the D1 discovery-independent walk-up guard (`_inside_repo_worktree`, `:450-476`), moves the default `MAX_DEPTH` **3 → 4** (`:496`), and **regresses** the census KV bracket to the malformed `[^[:space],}]` (`:821`). |
| `a21c6e2b0` | the branch tip ("final-gate revision"). The walk-up (`_inside_repo_worktree`, `:567-597`) now tests `-e "$dir/.git"` — an **ENTRY** (a DIRECTORY for a main worktree, a FILE for a linked worktree) — so the interior of a **linked** worktree is covered too (the fence's own B1 clause); `MAX_DEPTH=4` (`:618`). The census extraction is **rewritten** to a two-pass `grep -o` form with the **correct** bracket `[^[:space:,}]` (`:954-958`); the header carries an **M2** clause documenting the defect (`:950-953`); and `tests/unit/test_disk_sweep_fence.py::test_m2_kv_census_form_yields_paths` pins the KV form. |

**The fence blob WILL MOVE.** The skill lane's final gate came back **NEEDS-REVISION**, so the
fence is not settled. That is the reason the envelope's `EXPECTED_BLOB_SHA256` is an **unresolved
placeholder** rather than a literal (`README.md` §1; `decisions.md` D4). The blob at the tip is
sha256 `01a50e77e8e53b9e9d07d7a2d44c0cd466a31c17f1600e5685f59af5e47858a0` (git blob OID
`49507d700c9631aa8080b33c249b6025c6f772e6`); the superseded blob was
`51bc5ac83adf83984400d0ecefc9001626c0e356284ac985885734b4654b234f`. **Both are historical
measurements, and neither may be pasted into the envelope** — the envelope binds a blob at a merge
commit that does not exist yet.

---

## 2. THE INCIDENT SHAPE THIS LANE CLOSES

An **EARLIER** fence version **FALSE-CLEARED** a standalone clone that discovery had missed: it
printed `FENCE_OK` for that clone and for a file inside it and **exited 0** — "cleanup may proceed"
on a path that should never have been swept.

**The mechanism is visible in §1.1.** At `127af7fc4` there is **no** discovery-independent guard,
so a repo the discovery never derived is simply not in the membership set, and everything under it
clears. The false clear is not a bug in the membership check; it is the **absence** of a check
that does not depend on the thing that failed.

**The CURRENT fence REFUSES the same paths** — verdict `REFUSED_REGISTERED_WORKTREE`, reason
`repo_working_tree` — and **exits 4**.

**And that is exactly why the guard is DISCOVERY-INDEPENDENT.** It walks **UP** from the
candidate for a `.git` entry and **never consults the derived repo set**, so it fires **precisely
when discovery MISSED the repo**. A partial membership set cannot clear anything; a guard that
read the same set the discovery produced would miss exactly what the discovery missed. The
guard's entire value is that it is **independent of the thing it guards against**.

**Which `.git`? — and why the envelope must not depend on the answer.**

- At `cbe2304dc` the walk tested `-d` — a `.git` **DIRECTORY**. A standalone clone's `.git` is a
  directory, so the false-clear shape is closed there. But a **linked** worktree's `.git` is a
  **FILE**, so the interior of such a worktree was **NOT** covered by the walk-up; protection
  there was **registry membership only**.
- At the tip `a21c6e2b0` the walk tests `-e` — an **ENTRY**: directory OR file — and covers the
  linked-worktree interior as well.

**This widening is the tip's improvement, not the envelope's contract.** The envelope binds a
**blob at a merge commit that does not exist yet**; that blob may carry either behaviour. The
envelope therefore does **not** rely on the walk-up's width for any leg it must close — the
**INDEPENDENT ENUMERATION** leg (§4) carries that weight. This is a disclosure, not a defect, and
it is exactly why POPULATION and the DIVERGENCE CHECK are load-bearing and **may never be
dropped**.

---

## 3. VERDICTS, PRECEDENCE, EXIT MAP

### 3.1 Verdict precedence — a refusal ALWAYS short-circuits; `FENCE_OK` IS LAST

The fence's own header numbers the clauses zero-based, **FIRST MATCH WINS**, in the fence's
implementation order (`:52-69`):

| # | Verdict | Fires when |
|---|---|---|
| (0) | `REFUSED_PROTECTED` | the candidate is (or is under) a protected path, or its basename is `system.img` / matches `*.qcow2` |
| (1) | `REFUSED_ENUMERATION_ERROR` | discovery or listing failed for the candidate's root — **or the candidate set was EMPTY** |
| (2) | `REFUSED_LINKED_WORKTREE` | the candidate's `.git` is a regular FILE |
| (3) | `REFUSED_REGISTERED_WORKTREE` | the candidate is equal to, a component-wise **descendant** of, or a component-wise **ancestor** of a registered worktree; **or** it is inside a repo working tree found by the discovery-independent walk (reason `repo_working_tree`) |
| (4) | `FENCE_OK` | otherwise |

**No ordinals, no count.** The envelope does **not** reason about clause numbers and does **not**
count how many clauses fired. A refusal **short-circuits**: the first refusal wins, the remaining
clauses are not evaluated, and `FENCE_OK` is reachable only when **nothing** refused.

### 3.2 Exit map

| Exit | Meaning | What the caller does |
|---|---|---|
| **0** | EVERY candidate is `FENCE_OK` | cleanup may proceed (subject to every other gate) |
| **4** | AT LEAST ONE refusal, and no enumeration error | **HARD STOP — no delete verdict may be issued** |
| **3** | ANY enumeration / global error, even if refusals were also emitted | **structural inertness** — the WHOLE run is untrusted; rows ARE still printed |
| **2** | usage error / fence fault | fail closed |

**Precedence: 3 before 4.** An enumeration error outranks a refusal. Rows are printed on exit 3 —
classification output is produced — but "3" means the caller must treat the WHOLE run as
untrusted. **An EMPTY candidate file is an enumeration error too**: nothing was checked, so the
run must not be read as "everything is clear" (`:319-328`).

**Verified in the code** at the tail of the script (`:1615-1621`):

```sh
if [ "$HAS_ENUM_ERROR" -eq 1 ]; then
    exit 3
elif [ "$HAS_REFUSAL" -eq 1 ]; then
    exit 4
else
    exit 0
fi
```

### 3.3 The reason vocabulary

The complete emitted reason set is pinned by a test that compares the list, **as a set**, against
every reason literal in the script (`:337-351`): `ok`, `protected_path`, `git_is_file`,
`registered_worktree`, `registered_worktree_ancestor`, `repo_working_tree`, and seven
`enumeration_error:*` clauses (`no_repo_set`, `census_unreadable`, `census_unresolved`,
`git_missing`, `not_root_attributed`, `enumeration_failed`, `root_discovery_failed`).

**The envelope cites the REASON, never a clause ordinal.** A reason is a name the fence emits;
an ordinal is an index into an implementation order that the fence is free to change.

---

## 4. WHERE THE FENCE'S GUARANTEE STOPS — the disclosure

**The refusal set is BOUNDED BY ITS DISCOVERY.** A worktree of a repo the fence never discovered
cannot be matched against that repo's `git worktree list`. The guard that walks up for a `.git`
entry is discovery-independent and closes the "inside a repo working tree" case; but the
**registry-membership** check is only as complete as the **derived repo set**.

**Completeness therefore comes from the OPERATOR'S INDEPENDENT ENUMERATION — the envelope's
ground-truth leg — not from the fence.** That is a **disclosure, not a defect**. The fence's own
header says so twice: once in the D1 block (`:137-145`) and once in the `--help` text (`:311-317`).

**Consequence for the envelope, and it is not optional:** the **POPULATION** leg (the operator's
own enumeration of registered worktrees, enumerated independently of the fence's discovery) and
the **DIVERGENCE CHECK** leg (if the start-check says a path is a registered member and the fence
says `FENCE_OK`, that is a DIVERGENCE ⇒ **HARD STOP**) are **load-bearing and may never be
dropped**. Two implementations disagreeing is the signal; one implementation agreeing with itself
is not evidence.

---

## 5. THE DEFAULT DEPTH MOVED — "just use the default" is not a stable instruction

The envelope's committed default depth **MOVED FROM 3 TO 4 within one session**: `MAX_DEPTH=3` at
`127af7fc4`, `MAX_DEPTH=4` at `cbe2304dc` and at the tip.

**Why 3 was dangerous, measured on this host** (the fence's own depth contract, `:124-137`): with
`--root /home/nea` at `--max-depth 3` the discovery derives **12** roots and **MISSES 19**
registered worktrees, **including 7 MAIN CHECKOUTS**
(`/home/nea/Code/opensource-projects/{Hy-Memory,LightRAG,MemoryScope,ReMe,TokenEconomizer,llm-supervisor-proxy,tencentdb-agent-memory}`);
at `--max-depth 4` the same root derives **19** roots and **misses none**. Under the asymmetry
rule a doubt is a refusal, so **a default that can silently miss worktrees is a FALSE-CLEAR
DEFAULT** — the default was therefore changed to 4.

**But the envelope does not rely on the default either.** The default is a property of a blob that
**will move**; the committed default already moved once inside one session. **The invocation pins
the roots and `--max-depth 4` explicitly, and never relies on the default.** The assertion is not
a count — it is read from the fence's own printed **`# flags:`** line (`:1444`), which records
`--max-depth 4` (see `decisions.md` D2 for why the *configuration* is asserted from the printed
line while *counts* are not).

`/home/nea/Code` is a **load-bearing root** and is never dropped from the pinned root list.

---

## 6. THE CENSUS FALLBACK REGEX — and two CORRECTIONS to the claim carried into this lane

**The operational requirement (unchanged): THE CENSUS MUST BE JSON-QUOTED.**

**The defect.** The census's KV (non-JSON) fallback used a **malformed** bracket expression —
`[^[:space],}]`, an **unterminated** `[:space` character class (the correct form is
`[^[:space:,}]`). GNU `sed` rejects it, the extraction yields **nothing**, and a **non-JSON census
degrades to zero paths** — which the structural-inertness guard then **REFUSES** (exit 3,
`enumeration_error:census_unresolved`). **This FAILS CLOSED: a false refusal, not a false clear.**
The safe direction, but a real refusal that costs the operator a run.

> ### ⚠ CORRECTION 1 — the defect was a REGRESSION, not a byte-identical carry-over.
>
> The claim carried into this lane was that the malformed bracket was "carried over
> byte-identically from the earlier commit". **Measured, it is the other way round.**
>
> | Commit | Line | Bracket | Shape |
> |---|---|---|---|
> | `127af7fc4` | `:720` | `[^[:space:,}]` | **CORRECT** — `[:space:]` terminated, comma present |
> | `cbe2304dc` | `:821` | `[^[:space],}]` | **MALFORMED** — `[:space` unterminated |
>
> The malformed form was **introduced by `cbe2304dc`**. The earlier commit carried the correct one.
> The **consequence** is unchanged (fail-closed, zero paths, exit 3) and the **operational rule**
> is unchanged (quote the census as JSON) — only the provenance was wrong, and the direction of
> the drift is the opposite of what was carried in.

> ### ⚠ CORRECTION 2 — at the branch tip the defect is FIXED and PINNED; "UNTESTED" was true of
> `cbe2304dc`, not of the tip.
>
> At `a21c6e2b0` the census extraction is **rewritten**: a two-pass `grep -o` form that takes
> **every** occurrence (the old `sed -n 's/.*"path"...//p'` was greedy — one match per line, the
> LAST `"path"` key — so two objects on one line yielded one path and the other was silently
> dropped), with the **correct** bracket `[^[:space:,}]` (`:954-958`). The header carries an **M2**
> clause documenting the defect and its consequence (`:950-953`), and
> `tests/unit/test_disk_sweep_fence.py::test_m2_kv_census_form_yields_paths` **pins the KV form**.
> The tip also pins the mixed-form case (`test_minor2_mixed_json_and_kv_census_yields_both_paths`).

**Why this lane records the correction rather than banking the claim.** The envelope binds a blob
at a merge commit that **does not exist yet**. That blob may carry the malformed form, the
rewritten form, or something between. The envelope therefore treats the census as **JSON-only**
— the one form that works in every version — and does **not** rely on the KV form being fixed.
**A corrected provenance is not a licence to relax a rule.**

---

## 7. The ceremony's own artifacts

| Artifact | Value | Kind of thing |
|---|---|---|
| The ceremony artifact's **immutable base** | the operator's **pre-existing weekly message**, captured **verbatim** — sha256 `9f3d85966abc86e2a94524bbb79c835d8a86c1d8a816789daabd1e5937a39144` | a **content digest of the operator's own message** |
| The ceremony **row id** | `34464b40-d1c1-42c7-9fee-78fed75610a5` | the ceremony's **SUBJECT** — the armed weekly `central-maintenance-weekly-v2` row — **not a dispatch event**; the row **persists in the daemon's DB** |

**The base is frozen, and the legs are added below it.** The envelope never rewrites the head.
(The two historical job ids that appear in the operator's prose inside that frozen head are
**RECORDED, not purged** — `decisions.md` D5.)

**Why the row id is a legitimate cite and a job id is not.** A job id names a **dispatch event**
and evaporates when the queue prunes it; a cite that resolves only while a row still exists is
not a cite. The ceremony row is the **subject** of the ceremony and it persists — so it belongs
in the envelope, while a job id does not.

---

## 8. What the envelope does with these facts — the pointer

The envelope's own rulings live in `decisions.md`; the map from a fact above to the ruling that
binds it:

| Fact | Bound by |
|---|---|
| §1 read-only by construction · §3.2 exit map | the DELETE-PATH gate: only exit 0 may proceed, and only on `FENCE_OK` |
| §2 the false clear · §4 the disclosure | D1 legs L3 (POPULATION) and L4 (DIVERGENCE CHECK) |
| §5 the depth drift | D1 leg L5 (BOUND) + the pinned `--max-depth 4` asserted from `# flags:` |
| §6 the census defect | D1 leg L1/L2 (COMMIT + BYTES) + the JSON-only census requirement |
| §7 the frozen base and the row id | D3 (citation policy) + D5 (rule (c) as adjudicated) |
