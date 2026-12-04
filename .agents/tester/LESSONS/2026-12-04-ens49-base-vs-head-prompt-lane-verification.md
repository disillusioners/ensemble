# LESSONS — verifying a prompt-only lane against base AND against a tip that is moving (ENSEMBLE-49, 2026-12-04)

Six durable lessons from two rounds of staged verification of the Close-After-Merge prompt lane. Each one cost a wrong turn first.
All were measured read-only.

## 1. "Identical failed node ids" is NOT proof of a pre-existing red when the lane edited the named files

`test_prompt_section_reference_integrity.py` failed on 17 nodes at tip and base with identical node ids — but four nodes name
files the lane edited, and the node parameters are `filename+index`, so line drift can hide a real change behind an identical id.

**Recipe:** compare the **assertion messages**, not just the ids — `grep 'AssertionError' head.log | sort` vs the same on
`base.log` (diff rc=0 ⇒ byte-identical set). For the lane-edited files, compare the offending lines base-blob vs tip (sha256 of
the line content): the same bytes shifted +11 lines proved the same defect. Node ids alone decided "NEW=0" wrongly in at least
one plausible reading; the message-level diff is what made it decidable.

## 2. A `git archive` copy is a valid BASE (and TIP) fixture — but only for file-reading tests

Base and tip legs were measured without touching git state: `git archive <rev> | tar -x -C $SNAP` (no `.git` inside), then run
the SAME module with the SAME venv and `cwd=$SNAP`, so the test's `__file__`-relative `AGENTS_DIR` resolves to that revision's content.

Limits found (each bit once):
- A module that shells out to git (e.g. `sonic_agent_defs_checks.py` calls `git diff` before any leg; `test_aegis_security_family.py`
  has a node running `git diff <base> -- agents/worker/rule.md`) **fails in a git-less copy** — not a product defect. Run such
  nodes from a real checkout, or treat the copy as unusable for that module (`git diff` → "Could not access '<sha>'";
  `git rev-parse` → "fatal: not a git repository" — a message-grep health check would miss the difference).
- A fixed-base range pin (`git diff LANE_BASE..HEAD`) is **not measurable** in a copy; prove it with `git diff --name-only
  LANE_BASE origin/latest` instead (the range at base).
- `env -u POSTGRES_*` is a silent no-op — scrub per variable. And pytest does **not** auto-load `.env` here (only
  `launcher.sh load_env_file` does), so the effective DB under a scrubbed fence is the config default, never prod.

## 3. When the worktree is being edited by another lane, measure the COMMIT, not the tree — and say so

This lane's worktree was rewritten mid-verification (a "v4" editing lane, three write waves inside ~13 minutes). Symptoms:
a gate that had passed went red, `sha256sum -c` reported the seal stale, and a fixed-base fence's leg 1 (which runs the generator
over `--tree .`) reddened in proportion to the dirt (7 → 9 → 12 files).

**Recipe:**
- Before every measurement: `GIT_OPTIONAL_LOCKS=0 git status --porcelain` (expect 0) and `git diff --quiet origin/latest HEAD -- daemon/ tests/`.
- After every measurement: the same status count, plus `sha256sum -c agents/.prompt-artifacts.sha256 | grep -vc ': OK$'` (expect 0).
  A non-zero count means the tree moved under you — attribute it (dirt set ≡ drift set; drift count tracks dirt count) and
  re-measure in an isolated `git archive <tip>` copy.
- Prove the tip is internally consistent: for each changed file, `git show HEAD:<path> | sha256sum` vs the seal row vs the
  working-tree sha256 — `HEAD == seal` while `worktree != seal` isolates the drift to the uncommitted edits.
- A module whose leg measures the **committed** range (like the fence's leg 2) is immune; a leg that measures the **working
  tree** (like leg 1's generator `--check --tree .`) is not — say which leg you measured.

## 4. A fixed-base range pin can be structurally UNSATISFIABLE for the lane class it targets

`tests/unit/test_frontend_lane_agents_fence.py` pins "no `agents/` path in `LANE_BASE..HEAD`" with a fixed base, and its
docstring says a sanctioned prompt-writing lane "MUST re-scope this constant to that lane's own base". Measured: re-scoping to
the lane's own base still yields the lane's own writes inside the range (13 offenders) ⇒ the node can never pass for a lane that
legitimately writes `agents/`. Re-scoping is NOT a fix.

**Recipe:** before treating a lane-fence RED as blocking, ask whether the lane's own writes are inside the measured range. If
yes, the verdict belongs to the pin's owner. Attribution evidence: `git diff --name-only <PIN_BASE> origin/latest -- <path-class>`
(base range) vs `..HEAD`, plus the lane's own `git diff --name-only origin/latest HEAD -- <path-class>` (must equal the declared paths).

## 5. `/proc` occupancy scans have three blind spots — all measured

- **Raw-substring cmdline scans self-match.** `grep -l -a "<path>" /proc/[0-9]*/cmdline` returns ≥1 for every tree because the
  scanner's own argv contains the path. With the pattern supplied via `-f <file>` the count drops to 0. Implement the leg as an
  anchored per-arg match (cmdline is NUL-separated) and exclude the scanner's PID — otherwise the gate refuses everything.
- **`grep -c` exits 1 when it counts zero**, so `set -e` aborts on the *good* (unoccupied) case. Capture the count, then test rc.
- **`readlink -f` on a deleted cwd returns `"<path> (deleted)"`**, which a boundary-anchored pattern misses — a tree whose
  directory was removed under a live process is invisible to the cwd leg. Strip the suffix before matching.
- `readlink -f /proc/<pid>/exe` fully resolves symlinks, so an interpreter launched from `<tree>/.venv/bin/python` (uv layout:
  `.venv/bin/python -> ~/.local/share/uv/python/...`) resolves OUT of the tree and is invisible to the exe leg; only the cwd leg
  covers it.
- Prefix safety matters: `grep "^<tree>"` counts a sibling (`…wt-ifg-guard-r2` vs `…wt-ifg-guard`; `…-digest-base` vs `…-digest`).
  The boundary-anchored form `grep -c "^<realpath>/\|^<realpath>$"` separates them — prove it with a synthetic two-line input
  (old form 2, anchored form 1), because a live scan reads 0/0 when no sibling happens to be occupied.

## 6. Receipt formats must be able to express what actually happens

A refusal receipt with a singular `guard=<G#>` cannot encode a real multi-guard refusal (one observed tree failed G2 *and* G3).
Widen to `guard=G2+G3` or emit one line per failing guard. Same class of defect: a placeholder that is unbound in one legal state
(`wt.active.<branch>.<task-id>` when `<branch>` is `none` for a detached tree) and a step with no failure semantics
(`git fetch origin latest` when the fetch fails — should be fail-closed).

## 7. Digest spaces are not interchangeable

The seal tripwire's `current` is sha256 of file **bytes**; the git blob sha is sha1 of a header+content object. Comparing a
seal row against a blob sha (or vice versa) produces phantom mismatches. Quote the digest space explicitly:
base bytes `9ee75e1f…` / tip bytes `909eb745…` / WIP bytes `78eb31a6…`; git blobs `114276a9…` / `9007f0d8…` / `4a6e1fa6…`.
