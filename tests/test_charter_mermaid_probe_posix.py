"""Regression test: the charter mermaid render path runs under /bin/sh (dash).

The daemon's Bash tool executes through /bin/sh (= dash on this host), so
the charter render path's shell blocks must stay POSIX. The readiness
probe previously used the bash-only expansion `${var:0:1}` and died with
"Bad substitution" under dash, aborting the whole Step 5.0 block.

THREE legs:
  1. STATIC   — no `${var:N:M}` substring expansion in either file.
  2. STRUCTURAL — the Step 5.0 chain does not degrade on a warm probe
     (cheap; no toolchain needed).
  3. CONTRACT  — the Step 5.0..5.5 chain EMITS A REAL PNG (bytes > 0,
     PNG magic). Absence-of-error is what let the bashism pass review
     in the first place, so the artifact itself is the assertion.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
LIB_PATH = REPO_ROOT / "agents" / "charter" / "skills-template" / "install-mermaid-cli.lib.sh"
WORKFLOW_PATH = REPO_ROOT / "agents" / "charter" / "workflow.md"

BASHISM_RE = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*:[0-9]+:[0-9]+\}")


# --- helpers ------------------------------------------------------------


def _extract_bash_block_after_heading(text: str, heading: str) -> str:
    """The FIRST ```bash fence that follows `heading` in `text`."""
    idx = text.index(heading)
    rest = text[idx:]
    start = rest.index("```bash")
    start = rest.index("\n", start) + 1
    end = rest.index("```", start)
    return rest[start:end]


def _step5_blocks(text: str) -> list:
    """Steps 5.0 .. 5.5 of workflow.md as separate blocks, IN ORDER."""
    return [
        _extract_bash_block_after_heading(text, f"### Step 5.{n}") for n in range(0, 6)
    ]


def _synthetic_config(tmp_path: Path) -> tuple:
    """A synthetic WARM config: stand-in executables, mermaidCli 12."""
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
    return cfg, standin


# --- leg 1: STATIC -----------------------------------------------------


def test_no_bashism_substring_in_charter_files():
    for p in (LIB_PATH, WORKFLOW_PATH):
        text = p.read_text()
        matches = BASHISM_RE.findall(text)
        assert not matches, f"{p}: forbidden bashism ${{var:N:M}} found: {matches}"


# --- leg 2: STRUCTURAL (cheap; no toolchain) ---------------------------


def test_probe_under_sh_returns_zero_and_no_bad_substitution(tmp_path):
    cfg, standin = _synthetic_config(tmp_path)
    home = tmp_path / "home"
    home.mkdir()

    env = dict(os.environ)
    env["CHARTER_PUPPETEER_CONFIG"] = str(cfg)
    env["HOME"] = str(home)
    env["GOMODCACHE"] = "/home/nea/go/pkg/mod"  # fake-HOME fence: pin toolchain caches
    env["GOCACHE"] = "/home/nea/.cache/go-build"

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
    assert standin.is_file()


def test_step50_warm_path_does_not_skip(tmp_path):
    """CHEAP STRUCTURAL LEG of the warm-path contract.

    Proves the Step 5.0 chain does NOT degrade on rc=0 (no skip message,
    probe exports present). The CONTRACT LEG is
    `test_step5_chain_emits_png_end_to_end` — a real PNG, not the
    absence of a string.
    """
    cfg, standin = _synthetic_config(tmp_path)
    home = tmp_path / "home"
    home.mkdir()

    block = _extract_bash_block_after_heading(WORKFLOW_PATH.read_text(), "### Step 5.0")
    harness = block + '\necho "WARM_MMDC=$MMDC_BIN"\necho "WARM_PUPP=$PUPPETEER_EXECUTABLE_PATH"\n'

    env = dict(os.environ)
    env["CHARTER_PUPPETEER_CONFIG"] = str(cfg)
    env["HOME"] = str(home)
    env["GOMODCACHE"] = "/home/nea/go/pkg/mod"  # fake-HOME fence: pin toolchain caches
    env["GOCACHE"] = "/home/nea/.cache/go-build"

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


# --- leg 3: CONTRACT (a real PNG) --------------------------------------


@pytest.mark.timeout(300)
def test_step5_chain_emits_png_end_to_end(tmp_path):
    """CONTRACT LEG: the Step 5.0..5.5 chain must EMIT a real PNG.

    Executes the chain extracted from workflow.md under /bin/sh with the
    REAL installed toolchain and asserts the ARTIFACT: shell rc=0, the
    captured PNG is non-empty, and its first 8 bytes are the PNG magic.

    Requires the installed toolchain (mmdc + chromium + the promoted
    config). On a host without it the case SKIPS (never fails).
    """
    cfg_path = Path.home() / ".config" / "charter-mermaid-puppeteer.json"
    if not cfg_path.is_file():
        pytest.skip(f"installed mermaid config absent: {cfg_path}")
    try:
        cfg = json.loads(cfg_path.read_text())
    except Exception as exc:  # noqa: BLE001 - any parse failure = skip
        pytest.skip(f"installed mermaid config unreadable: {exc}")
    mmdc = cfg.get("mmdcPath") or ""
    chrome = (cfg.get("puppeteerConfig") or {}).get("executablePath") or ""
    if not mmdc or not os.access(mmdc, os.X_OK):
        pytest.skip(f"mmdcPath not executable: {mmdc!r}")
    if not chrome or not os.access(chrome, os.X_OK):
        pytest.skip(f"chromium executablePath not executable: {chrome!r}")

    # Step 5.0 sources the lib by REPO-ROOT-RELATIVE path; give the temp
    # cwd the same relative layout so the chain runs unmodified.
    workdir = tmp_path / "work"
    (workdir / "agents" / "charter" / "skills-template").mkdir(parents=True)
    shutil.copy2(
        LIB_PATH, workdir / "agents" / "charter" / "skills-template" / LIB_PATH.name
    )

    capture = tmp_path / "render.png"
    blocks = _step5_blocks(WORKFLOW_PATH.read_text())
    # The Step 5.1 trap deletes $TMPPNG on EXIT — capture the artifact
    # and its size INSIDE the script, before the trap fires.
    # The gate rule ("a skip message STOPS this turn") is modelled
    # explicitly: when Step 5.0 emits a skip signal the turn ends THERE,
    # before Steps 5.1-5.5, so NO PNG is ever persisted.
    # Step 5.0 runs inside a FUNCTION so its stdout can be captured
    # without a subshell (a dash function body is not a subshell, so the
    # probe's exports still reach Steps 5.4/5.5).
    script = (
        "charter_step50() {\n" + blocks[0] + "\n}\n"
        "CAPTURE_OUT=$(mktemp)\n"
        'charter_step50 > "$CAPTURE_OUT" 2>&1\n'
        'cat "$CAPTURE_OUT"\n'
        "if grep -qE \"Validation skipped|install_in_progress_other|"
        "install_self_heal_capped\" \"$CAPTURE_OUT\"; then\n"
        "  echo \"CHAIN_EMITTED_SKIP_SIGNAL — turn stops at Step 5.0, no PNG persisted\"\n"
        "  exit 91\n"
        "fi\n"
        + "\n".join(blocks[1:])
        + "\n"
        + f'cp "$TMPPNG" "{capture}" || exit 90\n'
        + 'echo "PNG_BYTES=$(wc -c < "$TMPPNG")"\n'
    )

    # The REAL installed config is read; only the lock dir is redirected
    # into the tmp HOME so the probe never touches ~/.cache/charter.
    home = tmp_path / "home"
    home.mkdir()
    env = dict(os.environ)
    env["CHARTER_PUPPETEER_CONFIG"] = str(cfg_path)
    env["HOME"] = str(home)
    env["GOMODCACHE"] = "/home/nea/go/pkg/mod"  # fake-HOME fence: pin toolchain caches
    env["GOCACHE"] = "/home/nea/.cache/go-build"

    proc = subprocess.run(
        ["sh", "-c", script],
        capture_output=True,
        text=True,
        cwd=str(workdir),
        timeout=600,
        env=env,
    )

    # ARTIFACT FIRST: the PNG is the contract, the rc is secondary.
    assert capture.is_file(), (
        "the Step 5 chain persisted NO PNG — chain output:\n"
        + proc.stdout[-4000:]
        + proc.stderr[-4000:]
    )
    assert capture.stat().st_size > 0, "captured PNG is empty"
    assert capture.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", capture.read_bytes()[:8]
    assert proc.returncode == 0, (proc.returncode, proc.stdout[-4000:], proc.stderr[-4000:])
    assert "Validation skipped" not in proc.stdout, proc.stdout
