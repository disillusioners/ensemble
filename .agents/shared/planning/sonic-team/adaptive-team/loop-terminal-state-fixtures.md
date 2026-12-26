# Adaptive loop terminal-state fixtures (adaptive-fix/B1)

Three recorded terminal-state artifacts and the guard's decision on each.
Re-run with:

```
cd /home/nea/ensemble-src-wt-adaptive-verify
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD /home/nea/ensemble-src/.venv/bin/python -c \
 "import sys; sys.path.insert(0,'.'); \
  from daemon.services.adaptive_loop_guard import evaluate, parse_recorded_state; \
  for f in ['loop-terminal-state-dispositioned.json','loop-terminal-state-escalated.json','loop-terminal-state-illegal-proceed.json']: \
    print(f, evaluate(parse_recorded_state('.agents/shared/planning/sonic-team/adaptive-team/'+f)).as_dict())"
```

## Case 1 — DISPOSITIONED (guard ACCEPTS)

File: `loop-terminal-state-dispositioned.json`
Recorded terminal state: DISPOSITIONED, all objections dispositioned, open_objection_count: 0, proceeded: false.
Guard outcome: well_formed=True, may_proceed=True, may_ship=True, terminal_state=DISPOSITIONED, open_objections=0. ACCEPTED.

## Case 2 — ESCALATED (guard ACCEPTS as well-formed escalated terminal state)

File: `loop-terminal-state-escalated.json`
Recorded terminal state: ESCALATED, at least one objection still OPEN, open_objection_count: 1, proceeded: false, shipped: false.
Guard outcome: well_formed=True, escalated=True, may_proceed=False, may_ship=False, terminal_state=ESCALATED, open_objections=1. ACCEPTED (as a legal escalation).

## Case 3 — ILLEGAL PROCEED (guard REFUSES)

File: `loop-terminal-state-illegal-proceed.json`
Recorded terminal state claimed DISPOSITIONED with an open objection AND proceeded=true/shipped=true.
Guard outcome: well_formed=False, may_proceed=False, may_ship=False, terminal_state=ESCALATED, open_objections=1. REFUSED.
This is the proof that "an OPEN objection at the cap cannot proceed/ship".
