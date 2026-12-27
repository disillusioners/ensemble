#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

# Self-test mode: feed a doc with a bogus NEW block and expect non-zero exit.
if [ "${VERIFY_APPLY_STEP_SELFTEST:-0}" = "1" ]; then
  tmpdir=$(mktemp -d)
  cat > "$tmpdir/doc.md" <<'EOF'
### H
OLD:
```
old line
```
NEW:
```
bogus new line that is not in the body
```
EOF
  rc=0
  if ! python3 - "$tmpdir/doc.md" <<'PY'
import re, sys
doc = open(sys.argv[1]).read()
old_body = "old line\n"
new_body = "different body\n"
def hunks(label):
    out = []
    for m in re.finditer(r'(OLD|NEW):\n```\n(.*?)\n```', doc, re.S):
        if m.group(1) == label:
            out.append(m.group(2))
    return out
ok = True
for h in hunks('OLD'):
    if h not in old_body:
        ok = False
for h in hunks('NEW'):
    if h not in new_body:
        ok = False
        print('MISSING NEW hunk:', h)
if ok:
    print('SELFTEST: (unexpected pass)')
    sys.exit(0)
else:
    print('SELFTEST: correctly failed on bogus NEW block')
    sys.exit(1)
PY
  then
    # The self-test is EXPECTED to fail (the bogus NEW hunk is not in the
    # body): capture the failure WITHOUT letting `set -e` abort the script
    # before the cleanup below - the temp dir must never leak.
    rc=1
  fi
  rm -rf "$tmpdir"
  exit $rc
fi

python3 - <<'PY'
import re, subprocess, sys
doc = open('.agents/shared/planning/disk-fence-host-aware/activation-apply-step.md').read()
old_body = subprocess.check_output(['git','show','v0.32.57:agents/maintenancer/skills-template/lane-disk-sweep.md']).decode()
new_body = open('agents/maintenancer/skills-template/lane-disk-sweep.md').read()

def hunks(label):
    out = []
    for m in re.finditer(r'(OLD|NEW):\n```\n(.*?)\n```', doc, re.S):
        if m.group(1) == label:
            out.append(m.group(2))
    return out

olds = hunks('OLD')
news = hunks('NEW')
print('parsed OLD hunks:', len(olds), 'NEW hunks:', len(news))
if len(olds) != 4 or len(news) != 4:
    print('FAIL: expected 4 OLD and 4 NEW hunks')
    sys.exit(1)

ok = True
for h in olds:
    if h not in old_body:
        ok = False
        print('MISSING OLD hunk in v0.32.57 body:\n' + h[:120] + '...')
for h in news:
    if h not in new_body:
        ok = False
        print('MISSING NEW hunk in current body:\n' + h[:120] + '...')
if ok:
    print('verify-apply-step: OK (all 4 OLD hunks in v0.32.57 body, all 4 NEW hunks in current body)')
    sys.exit(0)
else:
    sys.exit(1)
PY
