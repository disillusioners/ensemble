# HANDOFF — bash-refusal-typed-hint

**Commission:** the bash tool's refusal path — a TYPED envelope + a CORRECT hint (anomaly 15bbe043, critical).
**Base SHA:** `fc1a077fcfca937db9f96cf3cba80337c3953254` (origin/latest = v0.32.49 at the lane base; the live release `/home/nea/agents-ensemble/releases/current`). The project main_directory `/home/nea/ensemble-src` is parked at v0.30.9 and was NOT coded in — every module ran in a fresh worktree cut from the base.
**Integration branch:** `sonic/bash-refusal-typed-hint` (worktree `/home/nea/ensemble-src-wt-bash-refusal-hint`).
**Release: v0.32.51** — NOT v0.32.50: while this lane was in flight a concurrent lane (`bg-queue-peak-gate`) claimed the v0.32.50 slot, bumped the same four version-bearing files, and **pushed the `v0.32.50` tag** (peeled → its tip `c8bd757b4`). A pushed tag is never re-cut, so this lane's slot moved to v0.32.51. `origin/latest` was merged into the integration branch (cleanly, 27 files) and the version was re-bumped to 0.32.51.

## Files touched across modules

- **M1 `bashref-envelope`** — `daemon/services/ephemeral_leak_gate.py` (+161/−12). The ONLY source file changed by the lane.
- **M2 `bashref-tests`** — `tests/unit/tools/test_git_refusal_envelope.py` (NEW, 465 lines, 8 legs) · `tests/packs/ephemeral_commit_guard_test.sh` (the GATES list + the header's GATE FILES comment) · `.agents/tester/PACKS.md` (the `ephemeral_commit_guard_test` row).
- **M3 `bashref-survey`** — `.agents/shared/planning/sonic-team/bash-refusal-typed-hint/SURVEY.md` (NEW, 84 lines).
- **M4 `bashref-release`** — `daemon/__init__.py` · `pyproject.toml` · `uv.lock` · `tests/test_api.py` · `CHANGELOG.md` · `.agents/tester/PACKS.md` (the same row, re-stamped).
- **Developer lane (planning only, no source)** — `.agents/shared/planning/sonic-team/bash-refusal-typed-hint/briefs/{m1-envelope,m2-tests,m3-survey,m4-release}.md` + this `HANDOFF.md`.
- **NOT this lane's files** (carried by the concurrent upstream merge): `daemon/services/peak_hours.py`, the background-queue FIFO conversion, `daemon/migrations/versions/20261210_000001_system_background_queue_to_fifo_peak_gated.sql`, the `tests/job_queue/` legs, upstream's `CHANGELOG`/handoff — 27 files in the upstream merge.

## What changed

**The refusal now carries a typed envelope, and its destructive advice is attached only to the cause it describes.**

- **The refusal returns TWO lines** (`daemon/services/ephemeral_leak_gate.py` `refusal_text()`, :919). LINE 1 is the legacy `REFUSED: …` human text (same parts, same order, same join, same prefix — so every existing substring/`startswith("REFUSED")` assertion still holds). LINE 2 is a typed JSON envelope, key order fixed: `{ok, code, surface, reason, detail, hint, message}` with `ok=false` and `surface="bash.exec"`. The string is returned VERBATIM by all three seams — `daemon/tools/bash.py:1524`, `daemon/tools/proc_tools.py:2856`, `daemon/tools/service_tools.py:262` — none of which was edited.
- **The destructive clause is contained.** `refusal_text()` used to append `"relocate with mv, do NOT rm/discard."` to EVERY refusal. The clause is now a parameter (`relocate_tail`) that is passed ONLY by the 8 genuinely relocated-path sites (`code="git_ephemeral_path"`, whose own remedy is `_fix_for`, :894). The 14 benign-cause branches no longer carry it.
- **13 machine-matchable codes**, one per cause: `git_root_unverified`, `git_path_unexpanded`, `git_manifest_unresolvable`, `git_work_tree_redirected`, `git_repository_redirected`, `git_index_unverifiable`, `git_mass_deletion`, `git_operand_unreadable`, `git_patch_uninspectable`, `git_commit_paired_index_mutation`, `git_pull_refused`, `git_plumbing_refused`, `git_ephemeral_path`.
- **Each benign refusal names ITS OWN remedy** in `hint` — and no benign hint contains "mv" or "rm": the root-probe failure states the effective cwd and names `workdir=<repo path>` (two forms: no workdir supplied / a workdir supplied); an unexpanded `$VAR` in a git path names the expansion remedy; `git pull` names fetch+merge; plumbing verbs name the porcelain path; the commit+index-mutating pair names "stage in a separate call"; the mass-deletion branch names its own reset.
- **WHICH commands are allowed did NOT change** — this was a refusal-MESSAGE defect, not a permissions defect. The guard still fails closed exactly as before, and the RAM-guard envelope is byte-unchanged (its semantics, the 256 MiB floor, the ledger and the leak seam are untouched).
- **The survey** (M3, first-class deliverable): 23 refusal branches re-derived across the bash/proc/service surfaces — 14 destructive-on-benign (now 0), 9 correct-for-its-cause, 3 reconciler notes correct; the rest of the surface checked and found clean (the evidence is in `SURVEY.md`).
- **The pin**: the registered pack `ephemeral_commit_guard_test` grew 14→15 files, 533→541 nodes, and is GREEN at 541/541 on the merged tree (pytest 93.70 s; pack wall ~112 s) — net-new reds 0.
- **Release metadata**: version 0.32.51 (`daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py`), the `CHANGELOG.md` section for v0.32.51 (carrying the release-slot note), and the PACKS.md row re-stamped to 🟢 GREEN 541/541 naming `8c07c7eb9` (the house rule: the row names the last-pass code tip; the commit that re-stamps it is the next one).

## What is UNTESTED

- **M1** — the full unit suite was NOT run inside M1's worktree; the seven per-cause branches were exercised by targeted monkeypatch / direct command, not through the registered pack. Only THREE of the 13 codes have a dedicated leg (`git_root_unverified`, `git_path_unexpanded`, `git_ephemeral_path`); the other ten are covered behaviourally by the pre-existing guard matrices but their ENVELOPE (code/hint) is not pinned by a leg.
- **M2** — leg L1 pins the form-A hint literal only (the form-B literal is not pinned); the relocated-path class's hint literal is not pinned (the contract gives no verbatim literal for it); the merged-tree result was NOT measured inside M2's worktree — it was measured by the integrator at the merged tip instead.
- **M3** — a read-only survey: no automated test, and the counts were not cross-checked against a harness. **The survey's line numbers are against `fc1a077fc` and SHIFT after the merge** (the merged file carries +161 lines) — any follow-up must re-derive them.
- **M4** — none claimed beyond the pack run it performed itself.
- **INTEGRATION SEAMS (mine, unexercised)** — the two-line payload was NOT driven end-to-end through a live tool call: the **proc seam** (`proc_tools.py:2856`) and the **service seam** (`service_tools.py:262`) have NO leg that carries a refusal through them, so their behaviour with the new payload is untested (the survey confirms both return the string verbatim, but nothing proves the payload survives them). The envelope's `reason` field truncation at the first `" — "` (the full text stays in `message`) is not pinned by a leg. The release path was not exercised here: no daemon was started, no binary was built, no promote. The 2 pre-existing failures in `tests/unit/test_guideline_fail_closed_census_gate_pins.py` and the 11 in `tests/test_api.py` are UNFIXED by this lane (both proven to fail identically at the base).

## Known risks

- **The refusal's SHAPE changed** (two lines). A consumer that asserts on the WHOLE refusal string — rather than a substring — would break; the `REFUSED` prefix and the legacy text on LINE 1 keep the in-tree assertions valid, and the survey found no in-tree consumer that parses the refusal beyond the three verbatim seams.
- **The `code` is now a semi-public contract**: 13 codes that a later change must keep stable (or version). A lane or an operator matches on it mechanically — renaming one silently re-routes every matching consumer.
- **The guard is fail-closed security machinery**: the diff is message-only, but the refusal text is what an agent reads before retrying. A hint that names the wrong remedy would send an agent down the wrong path — which is why the seven generic-code branches were bounced once and re-coded per cause.
- **The RAM-guard LEAK SEAM is NAMED, not fixed** (the commission's rule): the v0.32.49 ledger-first closure was verified — `bash.py:1084`/`:1087`/`:1117` release in the `None`/raise arms and the lane's finally `:2190`/`:2204` releases by `reservation_id`; `proc_tools.py:407`/`:410`/`:439` the same. **Residual:** `guard.register` returns `None` on the absent-leader path WITHOUT self-releasing, relying on the lane's finally. A separate commission owns it; this diff stays on the refusal message.
- **The PACKS.md row was touched three times** (M2 stamped it 🟡 SPLIT; M4 re-stamped it 🟢 GREEN at 0.32.50; M4 re-stamped it again at 0.32.51). The merge ORDER carried the serialization — a reversed order would have re-introduced the SPLIT verdict. The row's sha (`8c07c7eb9`) is behind the merged tip by the house convention.
- **A cosmetic inconsistency, disclosed:** the CHANGELOG quotes the pack timings from the pre-commit run (90.67 s / 109 s wall) while the PACKS.md row quotes the commit-A' run (95.47 s / 113 s). Both are real measurements of the same tree content; they are not the same run.
- **The pack's wall time grew ~45 s** (541 nodes; the new file's `daemon.tools.instance` import costs ~3.5 s). The inner pytest budget (240 s) and the outer timeout (300 s) still hold, but the margin narrowed.
- **The version bump makes the tag↔version match load-bearing**: `scripts/upgrade/stage.sh:447-454` derives the manifest's `binary_version` from the tag and compares it with the daemon's self-reported `__version__` — "if they drift, the gate fails closed at promote". The tag MUST be `v0.32.51`.
- **The tag-to-tag delta against v0.32.50 is not this lane's work alone**: v0.32.50 is the concurrent lane's release; v0.32.51 = v0.32.50 + this lane's 10 commits (the guard's envelope, the 8 new legs, the survey, the release metadata) + the upstream merge. The v0.32.50 content is NOT part of this lane's change but IS in this release's tree.
- **Option (D) — the bash default-workdir resolution — was NOT built, because it ALREADY EXISTS** (`daemon/tools/instance.py` `get_current_workdir` → `_get_project_workdir` → `project.main_directory`; the auto-fill wrapper fills only a null workdir; wired at :6860). The one remaining path by which a non-repository effective cwd arises is the UNSCOPED-instance fallback (the daemon's install root). Improving THAT fallback is deferred to a separate, flag-gated commission: it changes the cwd for every bash call fleet-wide, and the guard must resolve the same effective cwd as the subprocess.
- **A benign cause was found that the commission did not name**: the guard takes the LAST git call's cwd, so a `git -C <dir>` whose directory is not a repository (not yet created, or not a checkout) yields the SAME root-unverified refusal. It shares the `git_root_unverified` code with an honest `hint`; a dedicated code for it is a possible follow-up.

## How to verify

```sh
# 1. the registered gate — 15 files / 541 nodes, GREEN expected
cd <the merged tree>
timeout 600 env PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python bash tests/packs/ephemeral_commit_guard_test.sh
#    expect: "541 passed" … "RESULT: PASS"

# 2. the envelope + the contained tail, in-process (no daemon needed)
python3 - <<'PY'
import json, tempfile
from daemon.services import ephemeral_leak_gate as elg
out = elg.check("git add -A", cwd=tempfile.mkdtemp(), env=None, input=None, workdir=None)
line1, line2 = out.split("\n")[0], out.split("\n")[1]
p = json.loads(line2)
assert list(p) == ["ok","code","surface","reason","detail","hint","message"], list(p)
assert p["ok"] is False and p["surface"] == "bash.exec"
assert p["code"] == "git_root_unverified", p
assert "workdir" in p["hint"]
assert "mv" not in p["hint"] and "rm" not in p["hint"], p["hint"]
assert line1.startswith("REFUSED")
assert "relocate with mv" not in out          # the destructive tail is GONE from a benign cause
print("envelope OK:", p["code"])
PY

# 3. the relocated-path class KEEPS its own advice (run in an ADOPTING checkout)
#    a commit carrying a .ephemeral pathspec -> code "git_ephemeral_path"
#    and the refusal still carries "relocate with mv, do NOT rm/discard."

# 4. the RAM-guard envelope is byte-pinned by leg L4 (daemon/services/ram_guard/** untouched)

# 5. the survey + the handoff
cat .agents/shared/planning/sonic-team/bash-refusal-typed-hint/SURVEY.md
cat .agents/shared/planning/sonic-team/bash-refusal-typed-hint/HANDOFF.md

# 6. the version (the tag MUST be v0.32.51)
grep -n '__version__' daemon/__init__.py; grep -n '^version' pyproject.toml
```

## Bash-raises used

none — no command in this lane needed a raise beyond the default 600 s budget (the pack's ~112 s wall and the stage's build were kept inside it; nothing exceeded the tool-layer cap).

## Complexity self-assessment

**medium.** The plan that drove the verdict: one source file carried the whole behavioural change (the message is assembled at a single point — `refusal_text()` — so the fix is surgical), the contract was frozen before dispatch, and *which commands are allowed* was explicitly out of scope, so the blast radius is the refusal TEXT only. Against that: the file is fail-closed security machinery whose refusal text is what an agent reads before retrying, so a wrong hint sends agents down the wrong path — which is why the seven generic-code branches were bounced once rather than accepted; and the survey found **14** destructive-on-benign branches where the commission had named **5**, so the code/hint table had to be re-derived and extended beyond the brief's table (the survey's per-cause codes are now the table). Two findings that a `low` verdict would have missed: the seven generic codes were a MISCODE for six of their causes (caught only by comparing the implementation against the survey), and the version↔tag coupling in `stage.sh` makes the release metadata a hard dependency of the tag, not a nicety.
Handover: none raised — the commission was assessed `medium` and proceeded. Option (D) was **deferred by decision, not by omission** — the leader's measurement, re-verified on the base SHA, shows the feature already exists; the remaining fallback is a separate, flag-gated commission (fleet-wide blast radius).
