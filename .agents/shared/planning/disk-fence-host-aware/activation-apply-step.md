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
