"""Regression test: charter mermaid readiness probe runs under /bin/sh (dash).

The daemon's Bash tool executes through /bin/sh (= dash on this host), so
the charter render path's shell blocks must stay POSIX. The readiness
probe previously used the bash-only expansion `${var:0:1}` and died with
"Bad substitution" under dash, aborting the whole Step 5.0 block.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
LIB_PATH = REPO_ROOT / "agents" / "charter" / "skills-template" / "install-mermaid-cli.lib.sh"
WORKFLOW_PATH = REPO_ROOT / "agents" / "charter" / "workflow.md"

BASHISM_RE = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*:[0-9]+:[0-9]+\}")


def test_no_bashism_substring_in_charter_files():
    for p in (LIB_PATH, WORKFLOW_PATH):
        text = p.read_text()
        matches = BASHISM_RE.findall(text)
        assert not matches, f"{p}: forbidden bashism ${{var:N:M}} found: {matches}"


def test_probe_under_sh_returns_zero_and_no_bad_substitution(tmp_path):
    standin = tmp_path / "standin"
    standin.write_text("#!/bin/sh\nexit 0\n")
    standin.chmod(0o755)

    cfg = tmp_path / "cfg.json"
    cfg.write_text(
        json.dumps(
            {
                "mermaidCli": 12,
                "mmdcPath": str(standin),
                "puppeteerConfig": {
                    "executablePath": str(standin),
                    "args": [],
                },
            }
        )
    )

    home = tmp_path / "home"
    home.mkdir()

    env = dict(os.environ)
    env["CHARTER_PUPPETEER_CONFIG"] = str(cfg)
    env["HOME"] = str(home)

    script = (
        f". {LIB_PATH}; "
        "probe_rc=0; charter_readiness_probe || probe_rc=$?; "
        'echo "probe_rc=$probe_rc"; exit 0'
    )
    proc = subprocess.run(
        ["sh", "-c", script], capture_output=True, text=True, env=env
    )

    assert "Bad substitution" not in proc.stderr, proc.stderr
    assert "syntax error" not in proc.stderr.lower(), proc.stderr
    assert "probe_rc=0" in proc.stdout, (proc.stdout, proc.stderr)
    assert proc.returncode == 0, (proc.returncode, proc.stdout, proc.stderr)


def _extract_step50_block():
    text = WORKFLOW_PATH.read_text()
    idx = text.index("### Step 5.0")
    rest = text[idx:]
    start = rest.index("```bash")
    start = rest.index("\n", start) + 1
    end = rest.index("```", start)
    return rest[start:end]


def test_step50_warm_path_does_not_skip(tmp_path):
    standin = tmp_path / "standin"
    standin.write_text("#!/bin/sh\nexit 0\n")
    standin.chmod(0o755)

    cfg = tmp_path / "cfg.json"
    cfg.write_text(
        json.dumps(
            {
                "mermaidCli": 12,
                "mmdcPath": str(standin),
                "puppeteerConfig": {
                    "executablePath": str(standin),
                    "args": [],
                },
            }
        )
    )

    home = tmp_path / "home"
    home.mkdir()

    block = _extract_step50_block()
    harness = block + '\necho "WARM_MMDC=$MMDC_BIN"\necho "WARM_PUPP=$PUPPETEER_EXECUTABLE_PATH"\n'

    env = dict(os.environ)
    env["CHARTER_PUPPETEER_CONFIG"] = str(cfg)
    env["HOME"] = str(home)

    proc = subprocess.run(
        ["sh", "-c", harness], capture_output=True, text=True, env=env, cwd=str(REPO_ROOT)
    )

    combined = proc.stdout + proc.stderr
    assert "Validation skipped" not in combined, combined
    assert "install_in_progress_other" not in combined, combined
    assert "install_self_heal_capped" not in combined, combined
    assert proc.returncode == 0, (proc.returncode, combined)
    assert "WARM_MMDC=" + str(standin) in proc.stdout, proc.stdout
    assert "WARM_PUPP=" + str(standin) in proc.stdout, proc.stdout
