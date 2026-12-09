"""Phase 2b T2.9 — the code writers: ONE re-pointed + THREE exempt.

design.md §6.5 B4 / decisions.md R5' (approver iteration 002, C-5):

* **RE-POINT (together)**: ``daemon/services/install_audit.py``
  (``INSTALL_AUDIT_RELATIVE_PATH`` → the ``.ephemeral/`` mirror) AND
  ``scripts/migrations/kms_lite_raw_row_migrate.py`` — the script imports
  the SAME constant; a single-sided re-point diverges the two consumers
  and is caught here (M-WRITER-1).
* **EXEMPT (record only — no code edit)**:
  - ``scripts/gen_tool_usage_allowlists.py`` — durable by necessity: the
    committed snapshot is read by ``stage.sh`` and shipped; ``--out`` is
    REQUIRED (the docstring example is illustrative).
  - ``daemon/checkpoint_metrics.py`` — ``tool-categories.json`` is
    durable by necessity: its absence folds every category into the
    reserved bucket; the pin is the PRESENCE obligation (M-WRITER-2).
  - ``daemon/services/tool_usage_digest.py`` — ALREADY-EPHEMERAL-BY-IGNORE:
    the default digest root is the ``digests/`` leaf the root
    ``.gitignore`` ignores; the stage leg reads the generator's committed
    allowlists/weights, NOT the digests.
"""
from __future__ import annotations

import importlib
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    ).stdout


# ── the ONE re-point (M-WRITER-1) ───────────────────────────────────────────


class TestInstallAuditRepoint:
    def test_install_audit_repointed_to_ephemeral(self, tmp_path):
        """M-WRITER-1 leg 1: the install-audit lane resolves under
        `.ephemeral/`, NOT under `.agents/` — and the resolved path is
        covered by the anchored `/.ephemeral/` ignore rule."""
        from daemon.services.install_audit import (
            INSTALL_AUDIT_RELATIVE_PATH,
            resolve_install_audit_path,
        )

        assert str(INSTALL_AUDIT_RELATIVE_PATH).startswith(".ephemeral/"), (
            "M-WRITER-1 RED signature: the install-audit lane is NOT "
            f"re-pointed ({INSTALL_AUDIT_RELATIVE_PATH})"
        )
        # I6: the RESOLUTION is adoption-gated — in an ADOPTING checkout the
        # lane resolves under the mirror (the re-point); in a non-adopting
        # one it keeps the COMMITTED path (nothing ignores .ephemeral/ there).
        adopting = tmp_path / "adopting"
        adopting.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "latest"], cwd=str(adopting),
                       capture_output=True, check=True)
        (adopting / ".agents").mkdir()
        (adopting / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
        path, is_fallback = resolve_install_audit_path(adopting)
        assert is_fallback is False
        assert path == adopting / INSTALL_AUDIT_RELATIVE_PATH
        probe = tmp_path / ".ephemeral" / "shared" / "planning" / "designer-agent" / "x"
        assert str(INSTALL_AUDIT_RELATIVE_PATH).startswith(".ephemeral/")
        check = subprocess.run(
            ["git", "check-ignore", "-v",
             f"{INSTALL_AUDIT_RELATIVE_PATH.as_posix()}.probe"],
            cwd=REPO_ROOT, capture_output=True, text=True,
        )
        assert check.returncode == 0 and "/.ephemeral/" in check.stdout, (
            "the re-pointed lane must be git-ignored by the anchored rule"
        )

    def test_a_non_adopting_checkout_keeps_the_committed_path(self, tmp_path):
        """I6: in a NON-ADOPTING checkout nothing ignores `.ephemeral/`, so
        the writer keeps the COMMITTED path — the re-point would only
        create an unignored tree (noise relocated, not new)."""
        from daemon.services.install_audit import (
            INSTALL_AUDIT_COMMITTED_RELATIVE_PATH,
            resolve_install_audit_path,
        )

        plain = tmp_path / "plain"
        plain.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "latest"], cwd=str(plain),
                       capture_output=True, check=True)
        path, is_fallback = resolve_install_audit_path(plain)
        assert is_fallback is False
        assert path == plain / INSTALL_AUDIT_COMMITTED_RELATIVE_PATH, (
            "I6 RED signature: the re-point applied in a NON-ADOPTING checkout"
        )

    def test_the_migration_script_accepts_either_suffix(self, tmp_path):
        """I6: the script accepts BOTH layouts — the re-pointed one and the
        COMMITTED one (the historical audit trail is tracked there)."""
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "kms_lite_raw_row_migrate_under_test",
            REPO_ROOT / "scripts" / "migrations" / "kms_lite_raw_row_migrate.py",
        )
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)

        from daemon.services.install_audit import (
            INSTALL_AUDIT_COMMITTED_RELATIVE_PATH,
            INSTALL_AUDIT_RELATIVE_PATH,
        )

        for layout in (INSTALL_AUDIT_RELATIVE_PATH, INSTALL_AUDIT_COMMITTED_RELATIVE_PATH):
            target = tmp_path / "prefix" / layout
            assert module._audit_workdir(target) == tmp_path / "prefix"

    def test_migration_script_repointed_together(self):
        """M-WRITER-1 leg 2: the migration script and install-audit share
        ONE re-pointed constant — the script IMPORTS it (identity), and
        carries NO local literal of the lane layout (a single-sided
        re-point — re-introducing a local literal on either side —
        diverges the consumers and REDs here)."""
        import daemon.services.install_audit as install_audit
        import scripts.migrations.kms_lite_raw_row_migrate as migrate

        # identity: ONE constant object serves both consumers
        assert migrate.INSTALL_AUDIT_RELATIVE_PATH is (
            install_audit.INSTALL_AUDIT_RELATIVE_PATH
        )
        assert migrate._DEFAULT_AUDIT_REL_PATH is (
            install_audit.INSTALL_AUDIT_RELATIVE_PATH
        )
        # no single-sided literal anywhere in the script:
        source = (REPO_ROOT / "scripts" / "migrations" / "kms_lite_raw_row_migrate.py").read_text()
        assert ".agents/shared/planning/designer-agent/install-audit" not in source, (
            "M-WRITER-1 RED signature: the migration script carries a "
            "LOCAL lane literal — a single-sided re-point diverges it "
            "from the shared constant"
        )
        # and the shared constant itself IS the re-pointed mirror shape:
        assert str(migrate._DEFAULT_AUDIT_REL_PATH).startswith(".ephemeral/")


# ── the THREE exemptions (record-only pins) ─────────────────────────────────


class TestExemptWriters:
    def test_checkpoint_metrics_exempt_stays_committed(self):
        """M-WRITER-2: `tool-categories.json` stays COMMITTED and PRESENT
        at its `.agents/shared/metrics/` path (durable by necessity — its
        absence folds every category into the reserved bucket).  The pin
        is the PRESENCE obligation."""
        from daemon import checkpoint_metrics as cm

        assert cm.TOOL_CATEGORY_ARTIFACT_RELPATH == (
            ".agents/shared/metrics/tool-categories.json"
        ), "RED signature: tool-categories.json was re-pointed"
        artifact = REPO_ROOT / cm.TOOL_CATEGORY_ARTIFACT_RELPATH
        assert artifact.is_file(), (
            "the committed tool-categories artifact is MISSING — every "
            "category would fold into the reserved bucket"
        )
        tracked = _git("ls-files", "--", cm.TOOL_CATEGORY_ARTIFACT_RELPATH)
        assert tracked.strip(), (
            "tool-categories.json must stay git-tracked (committed, not "
            "mirror-resident)"
        )

    def test_gen_tool_usage_allowlists_is_exempt_and_not_repointed(self):
        """The generator's `--out` is REQUIRED (no default) and the
        committed snapshot it documents stays at its `.agents/shared/
        planning/...` path — read by stage.sh, shipped as the release
        payload.  RED signature: the snapshot re-pointed or `--out`
        grown a default."""
        gen = (
            REPO_ROOT / "scripts" / "gen_tool_usage_allowlists.py"
        ).read_text()
        assert 'add_argument("--out", help="output JSON path")' in gen, (
            "RED signature: --out grown a default (it must stay REQUIRED)"
        )
        committed = (
            REPO_ROOT / ".agents" / "shared" / "planning"
            / "tool-usage-metrics-p1" / "allowlists.json"
        )
        assert committed.is_file(), "the committed allowlists snapshot is missing"
        tracked = _git("ls-files", "--", ".agents/shared/planning/tool-usage-metrics-p1/allowlists.json")
        assert tracked.strip(), "the committed snapshot must stay tracked"

    def test_stage_reads_survive_the_repoint(self):
        """M-WRITER-3: the stage leg still reads the committed allowlists
        snapshot from its committed path (the payload input survives any
        re-point).  The exact lines are pinned verbatim."""
        stage = (REPO_ROOT / "scripts" / "upgrade" / "stage.sh").read_text()
        assert 'local weights="$src_dir/tool-weights.json"' in stage
        assert 'local committed="$src_dir/allowlists.json"' in stage
        assert "tool-usage-metrics-p1" in stage

    def test_tool_usage_digest_exempt_already_ephemeral_by_ignore(self):
        """tool_usage_digest is ALREADY-EPHEMERAL-BY-IGNORE (C-5): the
        default digest root is the `digests/` leaf the root .gitignore
        ignores; zero tracked files under it.  RED signature: the ignore
        line removed or a digest file tracked."""
        import daemon.services.tool_usage_digest as tud

        assert str(tud.DIGEST_RELATIVE_DIR).replace("\\", "/") == (
            ".agents/shared/planning/tool-usage-metrics-p1/digests"
        )
        digest_dir = REPO_ROOT / tud.DIGEST_RELATIVE_DIR
        check = subprocess.run(
            ["git", "check-ignore", "-v", str(digest_dir / "probe.json")],
            cwd=REPO_ROOT, capture_output=True, text=True,
        )
        assert check.returncode == 0 and "digests/" in check.stdout, (
            "RED signature: the digest leaf is no longer git-ignored — "
            "the already-ephemeral-by-ignore exemption lapsed"
        )
        tracked = _git("ls-files", "--", str(tud.DIGEST_RELATIVE_DIR))
        assert tracked.strip() == "", (
            "RED signature: a digest file became TRACKED — the exemption "
            "premise (already-ephemeral-by-ignore) lapsed"
        )
