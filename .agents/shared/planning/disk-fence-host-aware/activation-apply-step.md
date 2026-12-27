# Activation apply-step (disk-fence-host-aware)

## 1. Surfaces that activate via the next release cut from latest
Release after v0.32.148 (merge this branch into latest, cut release, install, restart daemon).
Activates: scripts/maintenance/disk_sweep_fence.sh + disk_sweep_host_facts (now shipped via executor family + upgrade journal manifest); daemon/services/disk_watchdog/fences.py + actuation.py; skill template + skill-set.yaml.

## 2. Skill-bank apply-step (EXACT minimal before/after)
Body frontmatter version: 1.12.0 -> 1.13.0 (both body and skill-set.yaml).

Route A (release install with bumped YAML version): boot seeder refreshes bank because 1.13.0 > stored 1.2.0/1.3.0 under numeric semver comparison (_version_lt in daemon/services/skill_seed_service.py:216).

Route B (ad-hoc): PUT /skill-bank/{id} at daemon/routers/skill_bank.py:147-161 with the updated body.

NOT executed by this mission.

## 3. Operator confirmation checklist
- Mac protected list (PROPOSED): ~/agents-ensemble, ~/agents-ensemble-demo, ~/.cache/ari-patrol-evidence, ~/.cache/trivy-db, ~/.cache/osv-go-db, ~/go/pkg/mod.
- nea host key: keyed as "nea" (real hostname not determinable from repo evidence); operator must confirm key or set DISK_SWEEP_FENCE_HOST on the nea host before activation.
- Optional candidate (not shipped): ~/Library/Logs.
- Confirm M2 canonical date format (YYYY-MM-DD HH:MM or ISO with T/Z) and M3 lsof timeout knob (DISK_SWEEP_FENCE_LSOFF_TIMEOUT, default 10s).

## 4. Exact minimal before/after hunks for lane-disk-sweep.md (Route B curator apply)

### Protected-set section (old → new)
OLD:
```
- **(0) REFUSED_PROTECTED** - if the candidate is (or is under) a protected path, or its basename is `system.img` or matches `*.qcow2`, refuse with `REFUSED_PROTECTED` / reason `protected_path` (exit 4). The protected set is pinned (no off switch): `/home/nea/reclaim-archive`; the Android `system.img` (4,306,501,632 B = 4.31 GB decimal); the AVD `*.qcow2` (2,082,471,936 B = 2.08 GB decimal); plus the name-pattern backstop and additive `--protected`.
```
NEW:
```
- **(0) REFUSED_PROTECTED** - if the candidate is (or is under) a protected path, or its basename is `system.img` or matches `*.qcow2`, refuse with `REFUSED_PROTECTED` / reason `protected_path` (exit 4). The protected set is host-keyed via `scripts/maintenance/disk_sweep_host_facts` (no off switch): on the `nea` host it is `/home/nea/reclaim-archive`, the Android `system.img`, the AVD `*.qcow2`, and `/home/nea/opt/vkey-signing`; on this Mac host it is the live install/demo/cache/mod trees; plus the universal basename backstop (`system.img`, `*.qcow2`) and additive `--protected`. The sh fence and the daemon-side fence resolver resolve from the SAME source (one shared facts file).
```

### PROTECTED SET header (old → new)
OLD:
```
## PROTECTED SET - extended, never reclaimable

The protected set above (`9router*`, `v0*sidecars-preserved`, systemd/snap-private, `.X11-unix`) is extended by three entries:
```
NEW:
```
## PROTECTED SET - extended, never reclaimable (host-keyed)

The protected set is resolved from `scripts/maintenance/disk_sweep_host_facts` (single source of truth shared by the sh fence and the daemon). On an unresolved host key, an empty protected list, or a malformed facts source the fence REFUSES EVERY candidate (fail-closed) and never falls through to an empty set. The protected set above (`9router*`, `v0*sidecars-preserved`, systemd/snap-private, `.X11-unix`) is extended by the host-keyed entries:
```

### Fence recipe item 4 (old → new) — REPLACE THE ACTIVE ITEM ONLY (1 site); KEEP the quoted sentence
The OLD item-4 text occurs TWICE in the v0.32.57 body: once as the ACTIVE recipe item (in the `### Fence recipe (all four fences apply to every deletion)` section) and once as the QUOTED sentence (the `>` line) in the `## NEUTRALISATION OF A SUPERSEDED SENTENCE` section. Replace ONLY the ACTIVE item — the QUOTED sentence MUST be kept verbatim, because the VOID note below NAMES it ("the ported 1.0.0 body still carries ... item 4, this sentence verbatim") and replacing it would orphan that reference. The NEW text belongs at the ACTIVE item only; the shipped body carries exactly ONE occurrence of it.
OLD:
```
4. **Worktree disposition — REPORT ONLY** — a worktree qualifies as a removal candidate only when its HEAD is an ancestor of the current upstream tip AND its porcelain is clean AND nothing running holds a path inside it AND it is not part of a live commission. Dirt means sidecar-rescue (a durable copy with a sha manifest) or keep+flag. I never delete a worktree from this lane; I report the drift and route it.
```
NEW:
```
4. **Live-commission hard-keep (applies to EVERY deletion, not only worktrees)** — a candidate is KEPT (refused) when ANY of: (a) it belongs to a live commission's family (default name convention `*-live-*` on any path component/basename, always on, plus families declared via `--live-commission`/`--live-commissions-file`/`DISK_SWEEP_FENCE_LIVE_COMMISSIONS`); (b) a name-mate sibling under the same parent is held open by a running process (cwd, fd, executable, or root link) — the `cs-live-build` ↔ `cs-live-qa` shape; if process inspection (lsof) is unavailable or fails, (b) FAILS CLOSED (treat as held → keep) and the verdict says so; (c) any entry inside the candidate subtree was written/modified inside a live commission's active window [start, end=now or declared end] — per-ENTRY scan, top-level mtime is not sufficient. Malformed live-commission input is a usage error (exit 2): nothing is classified OK. The existing open-handle check still applies on top.
```

### VOID note (old → new)
OLD:
```
That sentence is hereby marked **VOID for worktree qualification**: it no longer authorises anything. A registered worktree NEVER qualifies as a removal candidate, regardless of HEAD ancestry, cleanliness, or commission status. The shell fence (`scripts/maintenance/disk_sweep_fence.sh`) is the authority: if this prose and the fence's behaviour ever disagree, the code wins and the prose is the defect to fix.
```
NEW:
```
That sentence's worktree-qualification claim is hereby marked **VOID**: a registered worktree NEVER qualifies as a removal candidate, regardless of HEAD ancestry, cleanliness, or commission status. The live-commission hard-keep above applies to EVERY deletion (worktree or not) — there is NO "no live-commission check for non-worktree paths". The shell fence (`scripts/maintenance/disk_sweep_fence.sh`) is the authority: if this prose and the fence's behaviour ever disagree, the code wins and the prose is the defect to fix. On an unresolved host key, an empty protected list, or a malformed host-facts source the fence refuses EVERY candidate (fail-closed) and never falls through to an empty set.
```

### Route B bank {id} lookup
`GET /skill-bank` handler at `daemon/routers/skill_bank.py:91-92` (`list_items`) returns `SkillBankItemListResponse` whose `items` are `SkillBankItemResponse` with fields `id: str` and `name: str` (defined `daemon/routers/skill_bank.py:58-60`) (per `daemon/routers/schemas.py` / skill bank model). Match `name == "lane-disk-sweep"`, take its `id`, then `PUT /skill-bank/{id}` with the updated body. No "query the DB" fallback.

## 5. Seeder comparison anchor
`daemon/services/skill_seed_service.py:216` defines `_version_lt` (numeric semver tuple comparison); the call site guarding the refresh is at `:436` (`elif _version_lt(existing.template_version, entry.version)`).
