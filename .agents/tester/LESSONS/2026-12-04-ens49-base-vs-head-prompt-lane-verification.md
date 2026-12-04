# LESSONS — verifying a prompt-only lane against base (ENSEMBLE-49, 2026-12-04)

Three durable lessons from the Close-After-Merge staged verification. Each one cost a worker a wrong turn first.

## 1. "Identical failed node ids" is NOT proof of a pre-existing red when the lane edited the named files

`test_prompt_section_reference_integrity.py` failed on 17 nodes at HEAD and at base with **identical node ids** — but four of
those nodes name files the lane edited (`sonic-developer/{rule,tools_note,workflow}.md`, `sonic-leader/workflow.md`), and the
node parameters are `filename+index`, so line-number drift can hide a real change behind an identical id.

**Recipe:** compare the **assertion messages**, not just the ids —
`grep 'AssertionError' <head.log> | sort` vs the same on `<base.log>` (diff rc=0 ⇒ byte-identical set), and for the touched
files compare the offending-token lines base-blob vs HEAD-working-copy. Node ids alone decided "NEW=0" wrongly in at least
one plausible reading; the message-level diff is what made it decidable.

## 2. Base comparison without a worktree: `git archive` + same venv + cwd=the snapshot

`git worktree add` is often forbidden in a verification lane (read-only git), so the base leg was measured from
`git archive origin/latest | tar -x -C $SNAP` (no `.git` inside). Running the SAME module there with the SAME venv
(`cd $SNAP && $WT/.venv/bin/pytest <module>`) makes the test's `__file__`-relative `AGENTS_DIR` resolve to BASE content.

Caveats that bit:
- A module that shells out to git (e.g. `sonic_agent_defs_checks.py` calls `git diff` BEFORE any leg runs) yields **zero leg
  verdicts** in a `.git`-less snapshot — the whole run aborts. Remedy: a read-only PATH shim mapping base-time `HEAD` →
  `origin/latest`, labelled EMULATED, cross-validated against pure-diff evidence (`git diff --name-only <base>..origin/latest`
  vs `..HEAD`) — or prove the leg with git alone and skip the snapshot run.
- A fixed-base range pin (`git diff LANE_BASE..HEAD`) is **not** measurable in a `.git`-less snapshot and is not base-equivalent:
  prove it with `git diff --name-only LANE_BASE origin/latest` instead (the range at base).
- `env -u POSTGRES_*` is a silent no-op; scrub per variable. And pytest does NOT auto-load `.env` here — only
  `launcher.sh load_env_file` does — so the effective DB name under a scrubbed fence is the config default, not the `.env` value.

## 3. A fixed-base range pin can be structurally UNSATISFIABLE for the very lane class it targets

`tests/unit/test_frontend_lane_agents_fence.py` pins "no `agents/` path in `LANE_BASE..HEAD`" with a fixed base, and its
docstring says a sanctioned prompt-writing lane "MUST re-scope this constant to that lane's own base". Measured: re-scoping
to the lane's own base still yields the lane's own writes inside the range (13 offenders) ⇒ the node can never pass for a
lane that legitimately writes `agents/`. A fixed base cannot separate "base drift from other lanes" from "the lane under test
wrote here".

**Recipe for future lanes:** before treating a lane-fence RED as blocking, ask whether the lane's own writes are inside the
measured range. If yes, the verdict belongs to the pin's owner, not the lane. Attribution evidence that settles it:
`git diff --name-only <PIN_BASE> origin/latest -- <path-class>` (base range) vs `... HEAD` and the lane's own
`git diff --name-only origin/latest HEAD -- <path-class>` (must be exactly the declared paths).

## 4. Bonus — G4-style occupancy scans over `/proc` have two blind spots

- `readlink -f /proc/<pid>/exe` fully resolves symlinks, so an interpreter launched from `<tree>/.venv/bin/python` resolves
  OUT of the tree (uv: `.venv/bin/python -> ~/.local/share/uv/python/…`) and is invisible to the exe leg; only the cwd leg
  catches it, and only when cwd is under the tree.
- `grep "^<tree>"` is prefix-unsafe: `ensemble-src-wt-ifg-guard-r2` counts against `ensemble-src-wt-ifg-guard`. Use
  `grep "^<tree>\(/\|$\)"`. Real sibling trees existed on this host on the verification day.
