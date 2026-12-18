"""Durability guards for the ari manifest ``auto_load`` flip.

The ari skill ``resource-threshold-response`` is flipped from
``auto_load: true`` to ``auto_load: false`` in the manifest. That
flip is only durable because of four properties, each proven here
against SYNTHETIC manifests + an in-memory bank repo (never a live
database):

1. **Higher-version re-seed carries ``auto_load``.** A manifest
   entry with ``auto_load=False`` and a STRICTLY HIGHER version than
   the bank row's ``template_version`` updates the row (content,
   description, category, version AND ``auto_load``) --
   ``SkillSeedService.seed_agent`` (``skill_seed_service.py``, the
   W4 version guard's update arm).
2. **Same-version re-seed is a no-op.** A re-seed at the same
   version leaves the bank row byte-untouched, so a bank-side flip
   (made at runtime, or written by an earlier higher-version seed)
   is NEVER reverted by a later seeding pass -- even if the manifest
   still says ``auto_load: true``.
3. **No collateral.** Flipping one agent's entry leaves every other
   agent's bank row alone, and the shipped manifests of the other
   auto-loading agents still carry ``auto_load: true``.
4. **Single decider.** ``SkillRepository.get_auto_load_skills`` (the
   agent-agnostic, project-wide query) has NO production callers --
   the per-agent bank query via the clone service is the only
   decider of what auto-loads.

Fences: every path used here is either ``tmp_path`` or anchored on
the imported module's own ``__file__`` (never ``$HOME``, never an
install directory); the engine is an explicitly constructed
``sqlite:///:memory:`` engine, so no ambient ``POSTGRES_*`` value is
ever consulted (nothing to scrub -- the connection string is not
config-derived).
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any, Iterator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

import daemon.services.skill_seed_service as _seed_service_module
from daemon.repositories.skill.repository import SkillRepository
from daemon.repositories.skill.skill_bank_repository import (
    SkillBankRepository,
)
from daemon.services.skill_seed_service import (
    SkillSeedService,
    parse_skill_set_file,
)


# ============================================================================
# Path fences
# ============================================================================

# Anchor the repo root on the code UNDER TEST (daemon/services/... ->
# parents[2] == repo root) instead of $HOME or an install dir. This
# guarantees the read-only manifest checks below inspect the SAME tree
# as the service they pin.
_REPO_ROOT = Path(_seed_service_module.__file__).resolve().parents[2]


def _guarded(root: Path, *parts: str) -> Path:
    """Resolve ``root / parts`` and refuse anything that escapes ``root``.

    The fence for every filesystem path this module touches outside
    ``tmp_path``: a symlink (or a ``..`` segment) that resolves outside
    the tree we mean to inspect is an assertion failure, never a silent
    read of some other directory.
    """
    root = root.resolve()
    candidate = root.joinpath(*parts).resolve()
    if candidate != root and root not in candidate.parents:
        raise AssertionError(
            f"path escape refused: {candidate} is outside {root}"
        )
    return candidate


# ============================================================================
# Fixtures
# ============================================================================


@pytest.fixture
def engine() -> Iterator[Engine]:
    """In-memory SQLite engine with the skill tables created.

    Explicitly constructed -- never derived from ambient config -- so
    no ``POSTGRES_*`` environment value can route this test at a live
    database.
    """
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()


@pytest.fixture
def repository(engine: Engine) -> SkillBankRepository:
    """``SkillBankRepository`` wired to the in-memory engine."""
    return SkillBankRepository(engine)


# ============================================================================
# Synthetic manifest helpers
# ============================================================================


def _manifest(skills: list[dict[str, Any]]) -> str:
    """Render a ``skill-set.yaml`` body from entry dicts."""
    lines = ["skills:"]
    for entry in skills:
        auto = "true" if entry["auto_load"] else "false"
        lines.extend(
            [
                f"  - name: {entry['name']}",
                f'    version: "{entry["version"]}"',
                f"    auto_load: {auto}",
                f"    category: {entry.get('category', 'maintenance')}",
                f'    description: "{entry.get("description", "synthetic")}"',
            ]
        )
    return "\n".join(lines) + "\n"


def _entry(
    name: str,
    *,
    version: str = "1.0.0",
    auto_load: bool = True,
) -> dict[str, Any]:
    """One synthetic manifest entry."""
    return {
        "name": name,
        "version": version,
        "auto_load": auto_load,
        "category": "maintenance",
        "description": f"{name} at {version}",
    }


def _write_agent(
    agents_root: Path,
    agent_id: str,
    entries: list[dict[str, Any]],
) -> Path:
    """Create ``agents_root/<agent_id>/{skill-set.yaml,skills-template/}``."""
    agent_dir = agents_root / agent_id
    (agent_dir / "skills-template").mkdir(parents=True, exist_ok=True)
    (agent_dir / "skill-set.yaml").write_text(
        _manifest(entries), encoding="utf-8"
    )
    for entry in entries:
        (agent_dir / "skills-template" / f"{entry['name']}.md").write_text(
            f"# {entry['name']}\n\nbody for {entry['name']} "
            f"v{entry['version']}\n",
            encoding="utf-8",
        )
    return agent_dir


def _seed(
    service: SkillSeedService,
    agent_id: str,
    agent_dir: Path,
) -> dict[str, int]:
    """Seed one agent from its synthetic manifest."""
    return service.seed_agent(
        agent_id=agent_id,
        agent_dir=agent_dir,
        skill_set_path=agent_dir / "skill-set.yaml",
    )


# ============================================================================
# (1) Higher-version re-seed carries the auto_load flip into the bank row
# ============================================================================


class TestManifestFlipUpdatesBankRow:
    """The W4 update arm writes ``auto_load`` -- the flip's carrier."""

    def test_higher_version_with_auto_load_false_flips_bank_row(
        self, repository: SkillBankRepository, tmp_path: Path
    ) -> None:
        agents_root = tmp_path / "agents"
        agent_dir = _write_agent(
            agents_root, "ari", [_entry("resource-threshold-response")]
        )
        service = SkillSeedService(
            skill_bank_repo=repository, agents_dir=agents_root
        )

        first = _seed(service, "ari", agent_dir)
        assert first["new"] == 1
        row = repository.get_by_name_and_agent(
            "resource-threshold-response", "ari"
        )
        assert row is not None
        assert row.auto_load is True
        assert row.template_version == "1.0.0"
        # The auto-load consumer sees it before the flip.
        assert [r.name for r in repository.get_auto_load_by_agent("ari")] == [
            "resource-threshold-response"
        ]

        # The flip: same entry, STRICTLY HIGHER version, auto_load false.
        _write_agent(
            agents_root,
            "ari",
            [_entry("resource-threshold-response", version="1.1.0", auto_load=False)],
        )
        second = _seed(service, "ari", agent_dir)

        assert second["updated"] == 1
        assert second["unchanged"] == 0
        flipped = repository.get_by_name_and_agent(
            "resource-threshold-response", "ari"
        )
        assert flipped is not None
        assert flipped.auto_load is False
        assert flipped.template_version == "1.1.0"
        assert "v1.1.0" in flipped.content
        # And the auto-load consumer no longer surfaces it: the bank
        # row is the single decider for the auto-load block.
        assert repository.get_auto_load_by_agent("ari") == []


# ============================================================================
# (2) Same-version re-seed never reverts a bank-side flip
# ============================================================================


class TestSameVersionReseedDoesNotRevertBankFlip:
    """Seeding is idempotent per version -- a bank flip is durable."""

    def test_runtime_bank_flip_survives_reseed_at_same_version(
        self, repository: SkillBankRepository, tmp_path: Path
    ) -> None:
        agents_root = tmp_path / "agents"
        agent_dir = _write_agent(
            agents_root, "ari", [_entry("resource-threshold-response")]
        )
        service = SkillSeedService(
            skill_bank_repo=repository, agents_dir=agents_root
        )
        _seed(service, "ari", agent_dir)

        # Simulate the runtime bank flip (auto_load true -> false)
        # without touching the manifest.
        row = repository.get_by_name_and_agent(
            "resource-threshold-response", "ari"
        )
        assert row is not None
        repository.update(row.id, auto_load=False)
        before = repository.get_by_name_and_agent(
            "resource-threshold-response", "ari"
        )
        assert before is not None
        assert before.auto_load is False

        # Re-seed the UNCHANGED manifest (still auto_load true, v1.0.0).
        result = _seed(service, "ari", agent_dir)

        assert result["unchanged"] == 1
        assert result["updated"] == 0
        after = repository.get_by_name_and_agent(
            "resource-threshold-response", "ari"
        )
        assert after is not None
        assert after.auto_load is False, (
            "same-version re-seed reverted a bank-side auto_load flip"
        )
        # UNTOUCHED, not merely equal on auto_load: no write happened.
        assert after.updated_at == before.updated_at
        assert after.content == before.content
        assert after.description == before.description
        assert after.template_version == before.template_version

    def test_manifest_edited_back_to_true_does_not_revert_flip(
        self, repository: SkillBankRepository, tmp_path: Path
    ) -> None:
        """After the higher-version flip, a same-version manifest edit
        back to ``auto_load: true`` still leaves the bank False."""
        agents_root = tmp_path / "agents"
        agent_dir = _write_agent(
            agents_root, "ari", [_entry("resource-threshold-response")]
        )
        service = SkillSeedService(
            skill_bank_repo=repository, agents_dir=agents_root
        )
        _seed(service, "ari", agent_dir)

        _write_agent(
            agents_root,
            "ari",
            [_entry("resource-threshold-response", version="1.1.0", auto_load=False)],
        )
        assert _seed(service, "ari", agent_dir)["updated"] == 1

        # Manifest edited BACK to auto_load true at the SAME version.
        _write_agent(
            agents_root,
            "ari",
            [_entry("resource-threshold-response", version="1.1.0", auto_load=True)],
        )
        result = _seed(service, "ari", agent_dir)

        assert result["unchanged"] == 1
        assert result["updated"] == 0
        row = repository.get_by_name_and_agent(
            "resource-threshold-response", "ari"
        )
        assert row is not None
        assert row.auto_load is False, (
            "re-seed at the bank's version reverted the durable flip"
        )


# ============================================================================
# (3) No collateral -- other agents keep their auto_load entries
# ============================================================================


class TestNoCollateral:
    """One agent's flip leaves every other agent's row alone."""

    def test_other_agent_rows_untouched_when_one_agent_flips(
        self, repository: SkillBankRepository, tmp_path: Path
    ) -> None:
        agents_root = tmp_path / "agents"
        dirs = {
            "ari": _write_agent(
                agents_root, "ari", [_entry("resource-threshold-response")]
            ),
            "tester": _write_agent(
                agents_root, "tester", [_entry("test-strategy")]
            ),
            "developer": _write_agent(
                agents_root, "developer", [_entry("dev-strategy")]
            ),
            "canary": _write_agent(
                agents_root, "canary", [_entry("injection-screen")]
            ),
            "sweeper": _write_agent(
                agents_root, "sweeper", [_entry("injection-screen")]
            ),
        }
        service = SkillSeedService(
            skill_bank_repo=repository, agents_dir=agents_root
        )
        assert service.seed_all()["new"] == 5

        others = {
            "tester": "test-strategy",
            "developer": "dev-strategy",
            "canary": "injection-screen",
            "sweeper": "injection-screen",
        }
        before = {
            agent: repository.get_by_name_and_agent(skill, agent)
            for agent, skill in others.items()
        }
        for row in before.values():
            assert row is not None and row.auto_load is True

        # Flip ONLY ari.
        _write_agent(
            agents_root,
            "ari",
            [_entry("resource-threshold-response", version="1.1.0", auto_load=False)],
        )
        assert _seed(service, "ari", dirs["ari"])["updated"] == 1

        ari_row = repository.get_by_name_and_agent(
            "resource-threshold-response", "ari"
        )
        assert ari_row is not None and ari_row.auto_load is False

        for agent, skill in others.items():
            after = repository.get_by_name_and_agent(skill, agent)
            assert after is not None
            assert after.auto_load is True, (
                f"{agent}/{skill} lost its auto_load entry as collateral"
            )
            assert after.updated_at == before[agent].updated_at


# ============================================================================
# (3b) Read-only: the shipped manifests still declare their auto_load entries
# ============================================================================


class TestShippedManifests:
    """Read-only pin on the real manifests -- no DB, no writes.

    Deliberately excludes ``agents/ari``: its manifest is the subject of
    the change, so pinning its value here would couple this module to
    the merge order.
    """

    @pytest.mark.parametrize(
        ("agent_id", "skill_name"),
        [
            ("tester", "test-strategy"),
            ("developer", "dev-strategy"),
            ("canary", "injection-screen"),
            ("sweeper", "injection-screen"),
        ],
    )
    def test_manifest_entry_keeps_auto_load_true(
        self, agent_id: str, skill_name: str
    ) -> None:
        agents_root = _guarded(_REPO_ROOT, "agents")
        manifest = _guarded(
            agents_root, agent_id, "skill-set.yaml"
        )
        assert manifest.is_file(), f"missing manifest: {manifest}"

        entries = {
            e.name: e for e in parse_skill_set_file(manifest)
        }
        assert skill_name in entries, (
            f"{agent_id} manifest lost {skill_name!r}"
        )
        assert entries[skill_name].auto_load is True


# ============================================================================
# (4) Single decider -- get_auto_load_skills has no production callers
# ============================================================================


class TestSingleDecider:
    """``SkillRepository.get_auto_load_skills`` is dead production code."""

    # Directories excluded from the production scan. ``tests`` is where
    # the method's own unit tests live; the rest are caches, VCS data,
    # vendored artefacts and the JS frontend -- none can call Python.
    _SCAN_SKIP = frozenset(
        {
            ".git",
            ".pytest_cache",
            "__pycache__",
            ".venv",
            "node_modules",
            "backup",
            "frontend",
            "dist",
            "build",
            "tests",
        }
    )

    def _production_py_files(self) -> list[Path]:
        """Every project Python file outside ``_SCAN_SKIP``."""
        root = _guarded(_REPO_ROOT, ".")
        return [
            p
            for p in sorted(root.rglob("*.py"))
            if p.is_file()
            and not (set(p.relative_to(root).parts) & self._SCAN_SKIP)
        ]

    def test_method_still_exists(self) -> None:
        """Anchor: the scan below is about a REAL method."""
        assert callable(
            getattr(SkillRepository, "get_auto_load_skills", None)
        )

    def test_no_production_callers(self) -> None:
        files = self._production_py_files()
        assert files, "scan found no production Python files"

        definition_file = (
            _guarded(_REPO_ROOT, "daemon", "repositories", "skill",
                     "repository.py")
        )
        docstring_file = _guarded(
            _REPO_ROOT, "daemon", "services", "context_messages.py"
        )

        raw_hits: dict[Path, list[int]] = {}
        call_hits: list[tuple[Path, int]] = []

        for path in files:
            try:
                source = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            for lineno, line in enumerate(source.splitlines(), start=1):
                if "get_auto_load_skills" in line:
                    raw_hits.setdefault(path, []).append(lineno)

            tree = ast.parse(source, filename=str(path))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Attribute)
                    and node.attr == "get_auto_load_skills"
                ) or (
                    isinstance(node, ast.Name)
                    and node.id == "get_auto_load_skills"
                ):
                    call_hits.append((path, node.lineno))

        # Raw substring hits: ONLY the definition + the docstring mention.
        assert set(raw_hits) == {definition_file, docstring_file}, (
            "unexpected production mention of get_auto_load_skills: "
            f"{ {str(p): ls for p, ls in raw_hits.items()} }"
        )

        # The AST-level references: only the FunctionDef name in the
        # repository (a Name node is NOT produced by a def -- the def's
        # name lives on FunctionDef.name, so zero hits expected) ...
        assert call_hits == [], (
            "get_auto_load_skills is referenced as a name/attribute in "
            f"production code: {[(str(p), n) for p, n in call_hits]}"
        )

        # ... and the context_messages mention is a DOCSTRING (a string
        # constant), never an expression or a call.
        doc_tree = ast.parse(
            docstring_file.read_text(encoding="utf-8"),
            filename=str(docstring_file),
        )
        mentions_in_strings = 0
        for node in ast.walk(doc_tree):
            if isinstance(node, ast.Constant) and isinstance(
                node.value, str
            ):
                mentions_in_strings += node.value.count(
                    "get_auto_load_skills"
                )
        assert mentions_in_strings == 1, (
            "expected exactly one docstring mention in "
            f"context_messages.py, found {mentions_in_strings}"
        )

        # And the sole definition is a method on SkillRepository.
        def_tree = ast.parse(
            definition_file.read_text(encoding="utf-8"),
            filename=str(definition_file),
        )
        defs = [
            node
            for node in ast.walk(def_tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == "get_auto_load_skills"
        ]
        assert len(defs) == 1
