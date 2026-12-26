# Red-set identity — post-fix-round-1 tip

Base: f521913e5 (v0.32.148). New tip: post-fix-round-1 (see git log).

## Measured (targeted legs)
- test_disk_sweep_fence.py: 7 base-identical reds remain (awk sandbox M1 + marker_integrity pre-existing); 102 passed, 4 skipped.
- test_disk_watchdog_fences_host_facts.py: 6 passed.
- K4a static/behavioral: pass.
- skill_head_guard: pass (1.13.0 pin).
- reclaim_same_fs_retired: pass.
- maintenance_acceptance_map: Br14 reds are base-identical (interpreter pin); P3 passes.
- sonic pack: LEG1 still fails on the 7 base-identical reds (environmental + marker_integrity); LEG2/LEG3 pass.

## Fixed by this round
B1 (subprocess removed), B2 (host pin), B3 (1.13.0), B4 (acceptance map), B5 (daemon/ token), B6 (RETIRED_LINE host-resolved), B7 (hermetic actuation tests + asyncio.run), B8 (host pin in _base_env), B9 (apply-step hunk2 blank line), B10 (pack residual).

## Residuals (base-identical/environmental, non-blocking)
7 awk-sandbox reds (macOS platform-binary SIGKILL), marker_integrity pre-existing.
