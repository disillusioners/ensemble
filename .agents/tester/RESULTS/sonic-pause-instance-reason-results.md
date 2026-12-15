# Sonic test results — pause-instance-reason

Verdict: TEST: PASS

## Packs / suites run
- Focused: `.venv/bin/python -m pytest tests/unit/tools/test_pause_resume_instance_tools.py -q --tb=line`
  → 34 passed, 0 failed (795 warnings)
- instance_tools regression (pre-existing check): `tests/unit/tools/test_instance_tools.py`
  → base fc11e0aec: 207 passed, 2 failed (same 2)
  → tip 4f35deaf: 207 passed, 2 failed (same 2) — not net-new

## Positive control (persistence)
Temp SQLite engine, InstanceOpsAudit.metadata.create_all(engine), wrapper with fake manager (.engine=engine, pause_instance_cascade mocked).
Call: pause_instance("target-x", reason="free text")
DB row: action="pause_instance", target="target-x", reason="free text" (verbatim), outcome="committed". PASS.

## Negative control (base vs tip)
Base wrapper (fc11e0aec, daemon.__file__=/home/nea/.ens-scratch/pause-reason-base/daemon/__init__.py):
  pause_instance("target-x", reason="free text") → ValueError: SuspendTurn(reason='free text') is not a valid SuspensionReason
Tip wrapper (4f35deaf, daemon.__file__=/home/nea/ensemble-src-wt-pause-reason/daemon/__init__.py):
  pause_instance("target-x", reason="free text") → GREEN {'paused': True, ...}
Sensitivity confirmed.

## No-reason regression (tip)
suspension_reason=None forwarded; no audit row written; no ValueError. (covered by TestPauseInstanceAuditChannel.test_no_reason_path_no_audit_row; focused suite 34 passed)

## Fence
git diff fc11e0aec..4f35deaf --stat → only daemon/tools/instance.py + tests/unit/tools/test_pause_resume_instance_tools.py. PASS.
