#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
python3 - <<'PY'
import re, subprocess, sys
doc = open('.agents/shared/planning/disk-fence-host-aware/activation-apply-step.md').read()
old_body = subprocess.check_output(['git','show','v0.32.57:agents/maintenancer/skills-template/lane-disk-sweep.md']).decode()
new_body = open('agents/maintenancer/skills-template/lane-disk-sweep.md').read()

# Extract OLD:/NEW: fenced blocks
def hunks(label):
    out = []
    for m in re.finditer(r'### .*?\n(OLD|NEW):\n```\n(.*?)\n```', doc, re.S):
        if m.group(1) == label:
            out.append(m.group(2))
    return out

ok = True
for h in hunks('OLD'):
    if h not in old_body:
        ok = False
        print('MISSING OLD hunk in v0.32.57 body:\n' + h[:120] + '...')
for h in hunks('NEW'):
    if h not in new_body:
        ok = False
        print('MISSING NEW hunk in current body:\n' + h[:120] + '...')
if ok:
    print('verify-apply-step: OK (all OLD hunks in v0.32.57 body, all NEW hunks in current body)')
    sys.exit(0)
else:
    sys.exit(1)
PY
