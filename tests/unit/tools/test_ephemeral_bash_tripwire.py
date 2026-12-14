"""Phase 2 T2.5 — the bash TRIPWIRE, TRIGGER-ONLY (design.md §2.8(a)).

The tripwire NEVER prevents: it is the cost gate for the post-call
reconciler.  M-TRIP-1: break the trigger (an `.agents` shape stops
firing) ⇒ the two trigger legs RED.  The inverse mutation (fire on
EVERYTHING) is caught by ``test_unmatched_command_pays_nothing``.

ROSTER legs (design §2.8 R1'): exactly 11 bash-only writers; the 3
no-write-path agents present and OUT of the matrix. (RE-PINNED 2026-12-14,
sonic-team/devv2-write-grant: developer[v2] left this class when its
tools.deny was emptied per the Emperor decision 2026-12-14T02:12Z.
RE-PINNED AGAIN 2026-12-14, v2-parity-image-gen: the base `developer`
left this class too — its tools.deny was emptied in the same
consolidation (Emperor decision 2026-12-14 via Ari front door), so the
twins are identical write-capable agents.)
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import asyncio

from daemon.services.ephemeral_bash import tripwire
from daemon.tools import filesystem as _fs_module  # noqa: F401 (seam parity)

#: the bash MODULE (``daemon.tools`` re-exports shadow the submodule).
import importlib

_bash_module = importlib.import_module("daemon.tools.bash")


# ── the tripwire (TRIGGER ONLY) ─────────────────────────────────────────────


class TestTripwire:
    def test_ephemeral_class_shape_triggers(self):
        """M-TRIP-1 leg 1: a redirection into an ephemeral-class shape."""
        assert tripwire("echo x > .agents/tester/RESULTS/raw/o.txt") is True, (
            "M-TRIP-1 RED signature: an ephemeral-class write shape did "
            "NOT trigger"
        )

    def test_agents_literal_triggers(self):
        """M-TRIP-1 leg 2: any `.agents` literal (even a durable/read one)."""
        assert tripwire("cat .agents/shared/context.md") is True

    def test_unmatched_command_pays_nothing(self):
        """The COST leg: commands without an `.agents` literal never
        trigger (no enumeration).  The inverse mutation — fire on
        everything — REDs here."""
        for cmd in (
            "ls src",
            "pytest -q tests/unit",
            "git status",
            "echo hello world",
            "grep -r needle daemon/tools",
        ):
            assert tripwire(cmd) is False, (
                f"unmatched command triggered: {cmd!r} — the tripwire "
                "must stay free for commands that never mention .agents"
            )

    def test_wrapper_peeling_recursed(self):
        for cmd in (
            "env FOO=1 timeout 30 grep -r needle .agents/tester/RESULTS/raw",
            "nohup bash -c 'echo x' > .agents/y",
            "sudo tee .agents/tester/RESULTS/raw/o.txt </dev/null",
        ):
            assert tripwire(cmd) is True, f"wrapped shape missed: {cmd!r}"

    def test_quoting_respected(self):
        # A quoted PATH token still triggers …
        assert tripwire('echo x > ".agents/tester/RESULTS/raw/o.txt"') is True
        # … and a quoted PROSE mention triggers (over-fires by design —
        # trigger-only; it only costs one cheap enumeration).
        assert tripwire('git commit -m "mention .agents in the message"') is True

    def test_heredoc_target_triggers(self):
        assert tripwire("cat > .agents/x <<EOF\nbody\nEOF") is True

    def test_argv_form_triggers(self):
        assert tripwire(["bash", "-c", "echo hi > .agents/x"]) is True

    def test_tripwire_never_prevents(self, tmp_path):
        """The binding property: a TRIGGERED command still RUNS — the
        result is the command's output, never a refusal."""
        root = tmp_path / "repo"
        root.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        (root / ".agents" / "tester" / "RESULTS" / "raw").mkdir(parents=True)
        (root / ".gitignore").write_text("/.ephemeral/\n")
        out = asyncio.run(_bash_module.bash.ainvoke({
            "command": "echo wrote-it",
            "workdir": str(root),
            "timeout": 30,
        }))
        assert "wrote-it" in out, (
            f"the tripwire PREVENTED a triggered command (it must be "
            f"trigger-only): {out[:200]}"
        )
        assert "REFUSED" not in out

    def test_bash_seam_reconciles_after_a_triggered_write(self, tmp_path):
        """The full seam: bash writes an ephemeral-shaped file under
        `.agents/`; the tool result carries the reconciler's note and the
        file IS in the mirror."""
        root = tmp_path / "repo"
        root.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        (root / ".agents" / "tester" / "RESULTS" / "raw").mkdir(parents=True)
        (root / ".gitignore").write_text("/.ephemeral/\n")
        from daemon.services import ephemeral_leak_gate as LG
        from daemon.services import ephemeral_manifest as M
        from daemon.services import ephemeral_router as R

        R.reset_repo_root_cache()
        M._MANIFEST_CACHE.clear()
        LG._IGNORE_LINE_CACHE.clear()
        out = asyncio.run(_bash_module.bash.ainvoke({
            "command": "echo leaked-bytes > .agents/tester/RESULTS/raw/o.txt",
            "workdir": str(root),
            "timeout": 30,
        }))
        assert "EXIT CODE: 0" in out  # the command ran
        assert "[ephemeral-reconciled]" in out, (
            f"the reconciler note is missing from the tool result:\n{out[:400]}"
        )
        assert (root / ".ephemeral" / "tester" / "RESULTS" / "raw" / "o.txt").is_file()
        assert not (root / ".agents" / "tester" / "RESULTS" / "raw" / "o.txt").exists()

    def test_unmatched_bash_command_pays_no_enumeration(self, tmp_path):
        """A command that never mentions `.agents` produces no reconciler
        work and no note (the tripwire never armed it)."""
        root = tmp_path / "repo"
        root.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        (root / "out.txt").write_text("seed\n")
        out = asyncio.run(_bash_module.bash.ainvoke({
            "command": "echo appended >> out.txt",
            "workdir": str(root),
            "timeout": 30,
        }))
        assert "[ephemeral" not in out


# ── the ROSTER legs (design §2.8 R1') ───────────────────────────────────────

AGENTS_DIR = Path(__file__).resolve().parents[3] / "agents"
FS_TOOLS = {"list_directory", "read_file", "glob_files", "grep_files",
            "write_file", "edit_file"}
WRITE_TOOLS = {"write_file", "edit_file"}
#: design §2.8 R1' roster, RE-PINNED 2026-12-14 (sonic-team/devv2-write-grant):
#: developer[v2] left this class when its tools.deny was emptied per the
#: Emperor decision 2026-12-14T02:12Z ("Give it write tools (edit_file +
#: write_file)") — it is now a write-capable agent, not a bash-only writer.
#: RE-PINNED AGAIN 2026-12-14 (v2-parity-image-gen, Emperor decision via Ari
#: front door): the base `developer` left this class too — its tools.deny was
#: emptied in the same twins-consolidation, so it is write-capable as well.
#: 11 remain.
DESIGN_BASH_ONLY = [
    "aegis", "approver", "approver[v2]", "ari", "canary", "cracker",
    "hacker", "sonic-developer",
    "sonic-leader", "sonic-reviewer", "sweeper",
]
#: design §2.8 R1' — the 3 that deny bash as well: NO write path at all.
NO_WRITE_PATH = ["maintenancer", "project-manager", "skill-keeper"]


def _effective_tools(agent: str) -> set:
    meta = json.loads((AGENTS_DIR / agent / "meta.json").read_text())
    tools = meta.get("tools", {})
    allow = tools.get("allow", []) if isinstance(tools, dict) else (tools or [])
    deny = tools.get("deny", []) if isinstance(tools, dict) else []
    eff = set()
    for entry in allow:
        if entry == "filesystem":
            eff |= FS_TOOLS
        else:
            eff.add(entry)
    return eff - set(deny)


class TestWriterRoster:
    def test_exactly_11_bash_only_writers(self):
        """M-ROSTER-1: the bash write-side matrix is EXACTLY the re-pinned
        11 — agents with bash and WITHOUT an effective write_file/edit_file
        grant.  RED signature: a 12th agent gains the bash-only write
        path, or one of the 11 gains an FS write grant.
        (RE-PINNED 2026-12-14, sonic-team/devv2-write-grant: developer[v2]
        left this class when its tools.deny was emptied per the Emperor
        decision 2026-12-14T02:12Z. RE-PINNED AGAIN 2026-12-14,
        v2-parity-image-gen: the base `developer` left the class too when
        its tools.deny was emptied in the same twins-consolidation,
        Emperor decision 2026-12-14 via Ari front door — 12 -> 11.)"""
        bash_only = []
        for meta in sorted(AGENTS_DIR.glob("*/meta.json")):
            agent = meta.parent.name
            if agent.startswith("_"):
                continue
            eff = _effective_tools(agent)
            if "bash" in eff and not (WRITE_TOOLS & eff):
                bash_only.append(agent)
        assert sorted(bash_only) == sorted(DESIGN_BASH_ONLY), (
            f"the bash-only writer roster drifted: got {sorted(bash_only)}"
        )

    def test_no_write_path_agents_present_and_out_of_matrix(self):
        """The 3 no-write-path agents EXIST and carry NEITHER bash NOR an
        FS write grant — structurally OUT of the bash matrix (their
        writes cannot exist through the standard tools)."""
        for agent in NO_WRITE_PATH:
            meta = AGENTS_DIR / agent / "meta.json"
            assert meta.is_file(), f"{agent} is no longer a defined agent"
            eff = _effective_tools(agent)
            assert "bash" not in eff, f"{agent} gained bash — re-derive the roster"
            assert not (WRITE_TOOLS & eff), (
                f"{agent} gained a write tool — re-derive the roster"
            )
