# E2E Test Results: pending_count + Watchdog Auto-Complete

**Date**: 2026-05-25  
**Session**: ses_1a4dd794affe8jZGWv3ALzLFFj  
**Project**: agents-ensemble (`<uuid>`)

## Summary

All E2E tests **PASSED**. Both fixes verified working correctly.

## Test 1: pending_count Fix (3 Messages to Coder)

- **Instance ID**: `<uuid>`
- **Agent**: coder
- **Messages sent**: 3 ("Say hello", "Say goodbye", "Say thanks")
- **All messages**: completed successfully
- **Final instance status**: `completed` ✅ (not stuck in `running`)
- **Jobs stuck in processing**: 0 ✅
- **pending_count behavior**: No continuous increase. One expected `pending_count=1 but waiting_for=0` log entry during message processing — this is correct behavior (message in-flight, no children expected, instance proceeds to complete)
- **No "pending_count keeps increasing" pattern** ✅
- **Result**: **PASS**

## Test 2: Agent-to-Agent (Leader → Coder)

- **Leader Instance ID**: `<uuid>`
- **Leader Agent**: leader
- **Child instances**: 1 (`<uuid>`)
- **Leader final status**: `completed` ✅
- **All jobs completed**: yes (0 stuck in processing) ✅
- **No orphan warnings**: clean flow ✅
- **No false orphan detection**: ✅
- **Result**: **PASS**

## ensure.md Validation

- **dev.sh stable 30s**: PASS ✅

## Fixes Verified

1. **pending_count leak** — No longer keeps increasing after messages are consumed. Counter correctly tracks messages in-flight without leaking to 1, 2, 3...
2. **Watchdog auto-complete** — Jobs stuck in `processing` are properly handled when instance reaches `completed`/`terminated`
3. **Agent-to-agent communication** — Leader successfully spawns coder, sends message, receives child report, and completes without false orphans

## Overall Status: ✅ PASS
