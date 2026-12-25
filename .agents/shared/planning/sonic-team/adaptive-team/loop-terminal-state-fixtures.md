# Adaptive loop terminal-state fixtures (adaptive-fix/B1)

Two recorded terminal-state artifacts and the guard's decision on each.
Re-run with:

```
cd /home/nea/ensemble-src-wt-adaptive-verify
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD /home/nea/ensemble-src/.venv/bin/python -c \
 "import sys; sys.path.insert(0,'.'); \
  from daemon.services.adaptive_loop_guard import evaluate, parse_recorded_state; \
  for f in ['loop-terminal-state-approved.json','loop-terminal-state-escalated.json']: \
    print(f, evaluate(parse_recorded_state('.agents/shared/planning/sonic-team/adaptive-team/'+f)).as_dict())"
```

## Fixture (i) — all objections dispositioned → guard ACCEPTS

File: `loop-terminal-state-approved.json`
Recorded terminal state: DISPOSITIONED, open_objection_count: 0.
Guard outcome: well_formed=True, may_proceed=True, may_ship=True, terminal_state=DISPOSITIONED, open_objections=0. ACCEPTED.

## Fixture (ii) — open objection at the cap → guard REFUSES, yields ESCALATED

File: `loop-terminal-state-escalated.json`
Recorded terminal state claimed DISPOSITIONED with an open objection and a proceed/ship claim.
Guard outcome: terminal_state=ESCALATED, open_objections=1, may_proceed=False, may_ship=False. REFUSED (proceed/ship claim rejected).
