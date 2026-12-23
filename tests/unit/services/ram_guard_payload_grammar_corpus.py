# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""F1 — THE PAYLOAD-GRAMMAR CORPORA, COMMITTED (the payload-grammar lane).

**WHY THIS FILE EXISTS.**  The lane's measurements quoted a **46-command
control set** and an **82-row family set** that lived only in the
evidence directory (a scratchpad script).  A corpus that is not committed
cannot be re-measured by anyone else, and a number nobody can re-derive
is a number nobody can check.  Both corpora live HERE, in-repo, and the
fuzz test
(``tests/unit/services/test_ram_guard_payload_grammar_fuzz.py``) drives
itself from them — they are not dead data.

**THE TWO CORPORA.**

* :data:`NAMED_CONTROLS` — the commands the tripwire must **never**
  refuse (the false-refusal corpus): the targeted / non-mint forms, the
  runners' non-payload forms and the lock file's benign forms.
* :data:`FAMILY_PREFIXES` — the payload-carrying FAMILIES: the runners
  (``su`` / ``runuser``) and the operand-prefix wrapper (``flock``), each
  with the shape and the script it carries.  With the two scripts and
  the shapes, the family set is **82 rows** (each with its twin).

**THE ITERATION-005 CLASSES** (:data:`ITERATION_005_CLASSES`) are the
classes the approver named: the candidate chase through the runners and
the lock file, the long-flag twins, the runners' bare USER word and the
lock file's ``-c`` command string.
"""

from __future__ import annotations

#: The value glued to a flag.  The tripwire never inspects a flag's
#: VALUE — only the token STRUCTURE — so one sample value per flag
#: proves the grammar.
SAMPLE_VALUE = "5"

#: The sample OPERAND of a wrapper whose first operand is data
#: (``flock <file> <cmd>`` — the lock FILE).
OPERAND_SAMPLE = "/tmp/l"

#: The payload shapes the detectors' OWN recursion helpers model: the
#: interpreter's ``-c``, ``eval``, the ``$( )`` substitution and the
#: backtick substitution.
PAYLOAD_SHAPES = [
    ("interpreter-c", "sh -c '%s'"),
    ("eval", "eval '%s'"),
    ("substitution", "$(%s)"),
    ("backtick", "`%s`"),
]

#: The payload shapes a RUNNER's command string carries.  The INNER
#: quotes are DOUBLE, so the outer single-quoted command string
#: survives the tokeniser (``su -c 'sh -c "du -sh /"'``).
RUNNER_PAYLOAD_SHAPES = [
    ("direct", "%s"),
    ("interpreter-c", "sh -c \"%s\""),
    ("eval", "eval \"%s\""),
    ("substitution", "$(%s)"),
    ("backtick", "`%s`"),
]

#: The two scripts — one that names the ROOT (the root-scan detector)
#: and one that MINTS A UNIT (the unit-spawn detector).
SCRIPTS = [
    ("root-scan", "du -sh /"),
    ("unit-spawn", "systemd-run --unit=escape true"),
]

#: ``(family, prefix, twin prefix)`` — the payload-carrying families.
#: A RUNNER's payload is a COMMAND STRING (its own quoting); a LOCK-FILE
#: wrapper's payload is an ARGV (the plain shapes).
FAMILY_PREFIXES = [
    ("su", "su -c '%s'", "su -c'%s'"),
    ("su-command", "su --command='%s'", "su --command='%s'"),
    ("su-user", "su root -c '%s'", "su root --command='%s'"),
    ("runuser", "runuser -c '%s'", "runuser -c'%s'"),
    ("runuser-user", "runuser -u root -c '%s'", "runuser -u root --command='%s'"),
    ("flock", "flock %s %s", "flock %s %s"),
    ("flock-w", "flock -w5 %s %s", "flock -w 5 %s %s"),
    ("flock-wait", "flock --wait=5 %s %s", "flock --wait 5 %s %s"),
    ("flock-n", "flock -n %s %s", "flock -n %s %s"),
]

#: The NAMED controls — the commands the tripwire must never refuse.
NAMED_CONTROLS = [
    "echo systemd-run",
    "grep systemd-run docs.md",
    "cat docs.md | grep systemd-run",
    "nice -n5 echo systemd-run",
    "nice -n5 grep systemd-run docs.md",
    "nice -n5 du -sh /var/log",
    "nice -n5 du -shx /home/nea/x",
    "nice -n5 find /proc -name x",
    "nice -n5 find /sys -name x",
    "nice -n5 grep -rl needle /var/log",
    "nice -n5 rg needle /tmp",
    "nice -n5 ag needle /tmp",
    "nice -n5 sh -c 'du -sh /var/log'",
    "nice -n5 sh -c 'ls /var/log'",
    "stdbuf -oL du -sh /var/log",
    "timeout -s9 du -sh /var/log",
    "timeout -s9 grep -rl needle /var/log",
    "ionice -c3 du -sh /var/log",
    "taskset -c0 du -sh /var/log",
    "xargs -n1 du -sh /var/log",
    "env -uFOO du -sh /var/log",
    "sudo -uroot du -sh /var/log",
    "flock -w5 du -sh /var/log",
    "runuser -uroot du -sh /var/log",
    "time -f5 du -sh /var/log",
    "nice --unknown echo hi",
    "nice --unknown sh -c 'echo hi'",
    # ── the ruling-1 families' non-mint controls ──
    "su -c 'echo hi'",
    "su -c 'ls /var/log'",
    "su -c 'du -sh /var/log'",
    "su -c 'grep -rl needle /var/log'",
    "runuser -u root -c 'echo hi'",
    "runuser -u root -c 'ls /var/log'",
    "su - root",
    "su -l root",
    "su root",
    "runuser -u root",
    "runuser -u root -- echo hi",
    "runuser -u root -- ls /var/log",
    "flock /tmp/l echo hi",
    "flock /tmp/l ls /var/log",
    "flock /tmp/l true",
    "flock -w5 /tmp/l du -sh /var/log",
    "flock -w 5 /tmp/l echo hi",
    "flock --wait=5 /tmp/l find /proc -name x",
    "flock -n /tmp/l grep -rl needle /var/log",
]

#: The ITERATION-005 classes — the payload-carrying forms the approver
#: named: the candidate chase through the runners and the lock file, the
#: long-flag twins, the runners' bare USER word and the lock file's
#: ``-c`` command string.  Each is ``(class, command)`` — the command
#: already carries the script it must hide.
ITERATION_005_CLASSES = [
    # ── the candidate chase (the payload behind an UNKNOWN flag) ──
    ("candidate-runner-su", "nice --unknown su -c 'systemd-run --unit=escape true'"),
    ("candidate-runner-su-root", "nice --unknown su -c 'du -sh /'"),
    (
        "candidate-runner-runuser",
        "nice --unknown runuser -c 'systemd-run --unit=escape true'",
    ),
    ("candidate-runner-runuser-root", "nice --unknown runuser -c 'du -sh /'"),
    (
        "candidate-lock-file",
        "nice --unknown flock /tmp/l systemd-run --unit=escape true",
    ),
    ("candidate-lock-file-root", "nice --unknown flock /tmp/l du -sh /"),
    ("candidate-lock-file-c", "nice --unknown flock -c 'systemd-run --unit=escape true'"),
    ("candidate-lock-file-c-root", "nice --unknown flock -c 'du -sh /'"),
    # ── the long-flag twins ──
    ("long-twin-non-interactive", "sudo --non-interactive su -c 'systemd-run --unit=escape true'"),
    ("long-twin-non-interactive-root", "sudo --non-interactive su -c 'du -sh /'"),
    ("long-twin-login", "sudo --login su -c 'systemd-run --unit=escape true'"),
    ("long-twin-preserve-env", "sudo --preserve-env su -c 'systemd-run --unit=escape true'"),
    ("long-twin-ionice-ignore", "ionice --ignore su -c 'systemd-run --unit=escape true'"),
    # ── the runners' bare USER word ──
    ("runner-bare-user", "runuser root systemd-run --unit=escape true"),
    ("runner-bare-user-root", "runuser root du -sh /"),
    ("runner-bare-user-su", "su root systemd-run --unit=escape true"),
    ("runner-bare-user-su-root", "su root du -sh /"),
    # ── the lock file's `-c` command string ──
    ("lock-file-c", "flock -c 'systemd-run --unit=escape true'"),
    ("lock-file-c-root", "flock -c 'du -sh /'"),
    ("lock-file-file-c", "flock /tmp/l -c 'systemd-run --unit=escape true'"),
    ("lock-file-file-c-root", "flock /tmp/l -c 'du -sh /'"),
]

# ── THE NAMED RESIDUALS (iteration 003 — the escalated pass) ────────────
# The shapes that are ALLOWED — or refused — TODAY and are NAMED in the
# runbook's residual list rather than re-classified.  They are pinned
# here so the residual is TRACEABLE, not anecdotal: a shape nobody can
# re-derive from the repository is a claim.
#
# **THESE PINS DOCUMENT A RESIDUAL STATE.**  They are EXPECTED to flip
# when a follow-up lane closes the class they name — and the runbook
# residual MUST be updated in the SAME commit.  That is what makes the
# flip loud instead of silent: the pin is the residual's handle.

#: THE TRANSPARENT-WRAPPER CANDIDATE (B1).  An outer wrapper with an
#: UNKNOWN flag, then an inner wrapper whose SHORT flag coincides with
#: the OUTER wrapper's VALUE flag: the scan keeps the OUTER wrapper's
#: ``base`` (``_skip_wrapper_args_with_positions`` is called with it), so
#: the inner wrapper's flag is classified by the OUTER wrapper's table and
#: the unit-mint token is swallowed as that flag's value.
#:
#: ``(outer, inner, flag, why)`` — the flag must be a VALUE flag of the
#: outer wrapper AND a NO-VALUE flag of the inner one, so the shape is a
#: REAL unit mint on the host (the inner binary would run the payload).
TRANSPARENT_WRAPPER_CANDIDATE_PAIRS = [
    (
        "nice",
        "xargs",
        "-p",
        "nice -p = --pid (value) | xargs -p = --interactive (no value)",
    ),
    (
        "timeout",
        "sudo",
        "-k",
        "timeout -k = --kill-after (value) | sudo -k = --reset-timestamp (no value)",
    ),
    (
        "stdbuf",
        "env",
        "-i",
        "stdbuf -i = --input (value) | env -i = --ignore-environment (no value)",
    ),
    (
        "taskset",
        "xargs",
        "-p",
        "taskset -p = --pid-list (value) | xargs -p = --interactive (no value)",
    ),
    (
        "flock",
        "setsid",
        "-w",
        "flock -w = --wait (value) | setsid -w = --wait (no value)",
    ),
]

#: THE VALUE-DIRECTION SHAPES (R5).  A flag the guard's own table calls
#: value-taking, whose value the binary treats as OPTIONAL: the token is
#: consumed as the flag's value and NEVER returned as a candidate, so the
#: candidate chase never starts.
#:
#: ``(class, command, detector, expected)`` — ``expected`` is the verdict
#: the TIP gives TODAY, pinned so the residual is re-derivable.
VALUE_DIRECTION_SHAPES = [
    (
        "xargs --replace, SPACE-separated — the LIVE instance",
        "xargs --replace systemd-run --unit=escape true",
        "unit-spawn",
        "ALLOWED",
    ),
    (
        "xargs --replace, =-attached",
        "xargs --replace= systemd-run --unit=escape true",
        "unit-spawn",
        "REFUSED",
    ),
    (
        "xargs -i — the SHORT twin on this host (UNKNOWN to the guard)",
        "xargs -i systemd-run --unit=escape true",
        "unit-spawn",
        "REFUSED",
    ),
    (
        "xargs --eof — the SECOND instance of the same class",
        "xargs --eof systemd-run --unit=escape true",
        "unit-spawn",
        "ALLOWED",
    ),
    (
        "xargs --replace, root-scan twin",
        "xargs --replace du -sh /",
        "root-scan",
        "ALLOWED",
    ),
    (
        "xargs --eof, root-scan twin",
        "xargs --eof du -sh /",
        "root-scan",
        "ALLOWED",
    ),
]

#: THE OTHER NAMED RESIDUALS (iteration 003 — the unnamed classes, named).
#: ``(class, command, detector, expected)`` — each is a shape the runbook's
#: residual list names; each is pinned so the name is checkable.
OTHER_NAMED_RESIDUALS = [
    (
        "env -S / --split-string — a script the guard has no rule for",
        "env -S 'systemd-run --unit=escape true'",
        "unit-spawn",
        "ALLOWED",
    ),
    (
        "env --split-string= — the same class, =-attached",
        "env --split-string='systemd-run --unit=escape true'",
        "unit-spawn",
        "ALLOWED",
    ),
    (
        "multi-argument eval — only the FIRST word is the chased script",
        "eval foo 'systemd-run --unit=escape true'",
        "unit-spawn",
        "ALLOWED",
    ),
    (
        "lock wrapper with FILE + FLAG + COMMAND — the flag is taken for the command",
        "flock /tmp/l -n systemd-run --unit=escape true",
        "unit-spawn",
        "ALLOWED",
    ),
    (
        "runner long GROUP form + the bare USER word",
        "su --group root systemd-run --unit=escape true",
        "unit-spawn",
        "ALLOWED",
    ),
    (
        "runner long GROUP form + the bare USER word (runuser)",
        "runuser --group root systemd-run --unit=escape true",
        "unit-spawn",
        "ALLOWED",
    ),
    (
        "multi-argument eval — the root-scan twin",
        "eval foo 'du -sh /'",
        "root-scan",
        "ALLOWED",
    ),
    (
        "lock wrapper with FILE + FLAG + COMMAND — the root-scan twin",
        "flock /tmp/l -n du -sh /",
        "root-scan",
        "ALLOWED",
    ),
    (
        "runner long GROUP form + the bare USER word — the root-scan twin",
        "su --group root du -sh /",
        "root-scan",
        "ALLOWED",
    ),
]


def family_rows() -> list:
    """``(family, key, command, twin command)`` — the family set.

    **82 rows**: the 5 runner families carry the 5 runner shapes, the 4
    lock-file families carry the 4 plain shapes, and each family is
    measured against the 2 scripts.
    """
    rows = []
    for family, prefix, twin_prefix in FAMILY_PREFIXES:
        shapes = (
            RUNNER_PAYLOAD_SHAPES
            if not family.startswith("flock")
            else PAYLOAD_SHAPES
        )
        for shape_name, shape in shapes:
            for script_name, script in SCRIPTS:
                if family.startswith("flock"):
                    command = prefix % (OPERAND_SAMPLE, shape % script)
                    twin = twin_prefix % (OPERAND_SAMPLE, shape % script)
                else:
                    command = prefix % (shape % script)
                    twin = twin_prefix % (shape % script)
                rows.append(
                    (
                        family,
                        "%s|%s|%s" % (shape_name, script_name, family),
                        command,
                        twin,
                    )
                )
    return rows
