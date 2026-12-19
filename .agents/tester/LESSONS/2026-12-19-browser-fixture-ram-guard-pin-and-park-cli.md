# Browser fixture boot needs BOTH sweep pins; the harness CLI is `--phase <p>`; wake latency has two parts

Date: 2026-12-19 · Lane `fix/sidecar-notify-live-creator-refused` · GREEN run for product fix `61bfb4cc`

## 1. `tests/browser/README.md:107` omitted `ENSEMBLE_RAM_GUARD=0`
The documented fixture boot recipe carried only `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` (written before the RamGuard boot sweep existed). Without `ENSEMBLE_RAM_GUARD=0` the RamGuard sweep stops every `ensemble-exec-*` unit in the cgroup — that is why the developer's browser-leg boot was "refused by the RAM guard". With BOTH pins the fixture (`serve_qa_fixture.py`, :9899) + the raw-CDP harness (`qa_write_path_harness.mjs`, CDP :9333, vendored chromium-1223, zero npm deps) runs 28/28 legs in 43 s. The README line is corrected on the branch (test-doc fix). Rule stays: EVERY 2nd-daemon boot from a daemon-child shell carries both pins — in the recipe text too, not only in `base_env`.

## 2. Harness CLI shape
`tests/e2e/run_live_view_notify_real_creator.sh` passes `"$@"` to argparse: phases are `--phase up|red|down|park`; a bare positional `park` is rejected (`unrecognized arguments`). Split `up`/`red` phases cannot be used in the systemd sandbox (`KillMode=control-group` reaps the daemons when a phase exits) — `--phase park` is deliberately self-contained (boots, parks, waits for `<wave>/release`, tears down inside one 290 s watchdog).

## 3. Wake latency = immediate revive + variable claim
After the fix, notify → `running` is the DB-only revive prelude: 0.2 s (idle rig) to 1.7–2.0 s. The variable part is notify → MAIN's claim of the PENDING Task: 0.2 s when `ensemble_dev`'s queue is idle vs 30–35 s when other tenants' `system_parallel_queue` backlog is walked first (FIFO). The browser leg saw the whole gap sit between `running` and the LLM call (+22 s). When measuring "wake latency", report both numbers separately — the first is the door's, the second is the shared queue's.
