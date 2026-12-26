# Activation apply-step (disk-fence-host-aware)

## 1. Surfaces that activate via the next release cut from latest
Release after v0.32.148 (merge this branch into latest, cut release, install, restart daemon).
Activates: scripts/maintenance/disk_sweep_fence.sh + disk_sweep_host_facts; daemon/services/disk_watchdog/fences.py + actuation.py; skill template + skill-set.yaml.

## 2. Skill-bank apply-step (EXACT minimal before/after)
Body frontmatter version: 1.12.0 -> 1.13.0 (both body and skill-set.yaml).

Route A (release install with bumped YAML version): boot seeder refreshes bank because 1.13.0 > stored 1.2.0/1.3.0 under numeric semver comparison (_version_lt in daemon/services/skill_seed_service.py:216).

Route B (ad-hoc): PUT /skill-bank/{id} at daemon/routers/skill_bank.py:147-161 with the updated body.

NOT executed by this mission.

## 3. Operator confirmation checklist
- Mac protected list (PROPOSED): ~/agents-ensemble, ~/agents-ensemble-demo, ~/.cache/ari-patrol-evidence, ~/.cache/trivy-db, ~/.cache/osv-go-db, ~/go/pkg/mod.
- nea host key: keyed as "nea" (real hostname not determinable from repo evidence); operator must confirm key or set DISK_SWEEP_FENCE_HOST on the nea host before activation.
- Optional candidate (not shipped): ~/Library/Logs.

## 4. Exact minimal before/after hunks for lane-disk-sweep.md (Route B curator apply)

### Protected-set section (old → new)
OLD:
```
- **(0) REFUSED_PROTECTED** - ... The protected set is pinned (no off switch): `/home/nea/reclaim-archive`; the Android `system.img` ...; the AVD `*.qcow2` ...; plus the name-pattern backstop and additive `--protected`.
```
NEW:
```
- **(0) REFUSED_PROTECTED** - ... The protected set is host-keyed via `scripts/maintenance/disk_sweep_host_facts` (no off switch): on the `nea` host it is `/home/nea/reclaim-archive`, the Android `system.img`, the AVD `*.qcow2`, and `/home/nea/opt/vkey-signing`; on this Mac host it is the live install/demo/cache/mod trees; plus the universal basename backstop (`system.img`, `*.qcow2`) and additive `--protected`. The sh fence and the daemon (`daemon/services/disk_watchdog/fences.py`) resolve from the SAME source.
```

### Fence 4 (old → new)
OLD:
```
4. **Worktree disposition — REPORT ONLY** — a worktree qualifies as a removal candidate only when its HEAD is an ancestor of the current upstream tip AND its porcelain is clean AND nothing running holds a path inside it AND it is not part of a live commission. Dirt means sidecar-rescue ... I never delete a worktree from this lane; I report the drift and route it.
```
NEW:
```
4. **Live-commission hard-keep (applies to EVERY deletion, not only worktrees)** — a candidate is KEPT (refused) when ANY of: (a) ... (b) ... (c) ... Malformed live-commission input is a usage error (exit 2): nothing is classified OK. The existing open-handle check still applies on top.
```

### VOID note (old → new)
OLD:
```
That sentence is hereby marked **VOID for worktree qualification**: it no longer authorises anything. A registered worktree NEVER qualifies as a removal candidate, regardless of HEAD ancestry, cleanliness, or commission status. The shell fence (`scripts/maintenance/disk_sweep_fence.sh`) is the authority...
```
NEW:
```
That sentence's worktree-qualification claim is hereby marked **VOID**: ... The live-commission hard-keep above applies to EVERY deletion (worktree or not) — there is NO "no live-commission check for non-worktree paths". ... On an unresolved host key, an empty protected list, or a malformed host-facts source the fence refuses EVERY candidate (fail-closed) and never falls through to an empty set.
```

### Route B bank {id} lookup
Find the bank row id via `GET /skill-bank` (daemon/routers/skill_bank.py) listing skills; match `name == "lane-disk-sweep"`; use its `id` field. Alternatively query the DB `skill_bank` table. Then `PUT /skill-bank/{id}`.

## 5. Seeder comparison anchor
`daemon/services/skill_seed_service.py:216` defines `_version_lt` (numeric semver tuple comparison); the call site guarding the refresh is at `:436` (`elif _version_lt(existing.template_version, entry.version)`).
