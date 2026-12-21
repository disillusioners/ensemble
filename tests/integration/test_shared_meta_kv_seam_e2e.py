"""Scratch-DB E2E pin for the ambient Shared-Meta-KV seam (btcost-r2-m5).

WHY THIS FILE EXISTS
====================
``tests/integration/test_shared_meta_kv_e2e.py`` is a STUB: its own docstring
says the helpers it exercised were deleted and "there is nothing left to
exercise here end-to-end at this layer". It is also ``pytest.mark.integration``
and skips without ``OPENAI_API_KEY``, so it collects ZERO tests. The named
not-verifiable it stands for is therefore closed HERE, on the REAL surface:

* the REAL orchestrator :func:`daemon.services.context_messages.assemble_context_messages`,
* the REAL repositories (:class:`SQLModelInstanceRepository`,
  :class:`SQLModelProjectRepository`, :class:`SharedMetaKVRepository`),
* on a REAL file-backed SQLite database at ``tmp_path``.

DB recipe (BLUEPRINT §3, mirrors the W6 / C1′ real-DB pins):
file-backed SQLite at ``tmp_path`` + ``NullPool`` (NEVER ``StaticPool`` — the
QUARANTINE write-corruption pattern) + ``PRAGMA journal_mode=WAL`` +
``busy_timeout=10000`` + FK enforcement ON.

WHAT IS PINNED
==============
1. A HOLDING agent (``shared_meta_kv`` in its effective allow-list) gets the
   ``[SYSTEM CONTEXT: Shared Meta KV]`` block whose body is the COMPACT
   render (``json.dumps(sort_keys=True, separators=(",", ":"))``) and whose
   stable id is ``kv:{context_key}`` (the FULL resolved tree-root key).
2. A NON-HOLDER gets NO block AND NO KV read at all (the fetch is skipped —
   the fetched metadata feeds only this block).
3. The per-key / per-section render budget surfaces the omitted-key tail
   key ``_omitted_kv_keys`` (and the per-key truncation marker).
4. A decoy row seeded under a DIFFERENT partition key does not leak into the
   block (the partition binding, not merely "some row renders").

Run only this file::

    pytest tests/integration/test_shared_meta_kv_seam_e2e.py -v
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel

# Register every model so ``SQLModel.metadata.create_all`` builds the full
# schema (same recipe as the W6 / C1′ pins — without these imports the
# Instance / Project / SharedMetaKV tables are absent and the repositories
# raise ``sqlalchemy.exc.OperationalError``).
import daemon.repositories.instance.models  # noqa: F401
import daemon.repositories.project.models  # noqa: F401
import daemon.repositories.shared_meta_kv.models  # noqa: F401

from daemon.config import _reset_kv_ambient_for_tests
from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.project.models import Project, ProjectStatus
from daemon.repositories.project.repository import SQLModelProjectRepository
from daemon.repositories.shared_meta_kv.repository import SharedMetaKVRepository
from daemon.services import context_messages as cm
from daemon.services.context_messages import (
    KV_RENDER_KEY_CAP_CHARS,
    KV_RENDER_OMITTED_TAIL_KEY,
    KV_RENDER_SECTION_CAP_CHARS,
    KV_RENDER_TRUNCATION_MARKER,
    CONTEXT_KIND_SHARED_META_KV,
    assemble_context_messages,
)

TREE_ROOT_ID = "iid-kv-seam-root-0001"
PROJECT_ID = "proj-kv-seam-e2e"
DECOY_PARTITION = "iid-kv-seam-decoy-9999"

SENTINEL_KEY = "council_manifest"
SENTINEL_VALUE = "chair=alpha;members=alpha,beta,gamma"
DECOY_VALUE = "wrong-partition-decoy"


# ─── DB recipe (file-backed SQLite per BLUEPRINT §3) ────────────────────────


@pytest.fixture
def engine(tmp_path) -> Engine:
    """File-backed SQLite at ``tmp_path`` (NullPool + FK on + WAL)."""
    db_path = tmp_path / "shared_meta_kv_seam.db"
    eng = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )

    @event.listens_for(eng, "connect")
    def _enable(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.close()

    SQLModel.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()


class _RecordingKVRepo(SharedMetaKVRepository):
    """The REAL repository, recording every partition read.

    Subclassing (not mocking) keeps the read contract real: the recorded
    calls are exactly the reads the assembler would make in production.
    """

    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self.reads: list[str] = []

    def get_all_as_dict(self, context_key: str) -> dict[str, Any]:
        self.reads.append(context_key)
        return super().get_all_as_dict(context_key)


# ─── Seed helpers (REAL rows) ────────────────────────────────────────────────


def _seed_project(engine: Engine) -> None:
    now_iso = "2026-09-08T00:00:00+00:00"
    with Session(engine) as session:
        session.add(
            Project(
                project_id=PROJECT_ID,
                name="kv-seam-e2e",
                project_type="software",
                status=ProjectStatus.ACTIVE.value,
                description="btcost-r2-m5 KV seam pin project",
                project_metadata={},
                relationships={},
                created_at=now_iso,
                updated_at=now_iso,
            )
        )
        session.commit()


def _seed_tree_root(engine: Engine) -> None:
    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=TREE_ROOT_ID,
                agent_id="leader",
                agent_dir="./agents/leader",
                parent_id=None,  # the instance IS the tree root
                status=InstanceStatus.RUNNING.value,
                project_id=PROJECT_ID,
                instance_metadata={
                    "project_id": PROJECT_ID,
                    "project_injected": False,
                    "shared_context_injected": False,
                },
            )
        )
        session.commit()


def _build_manager(engine: Engine, kv_repo: _RecordingKVRepo):
    """Manager stub with REAL repositories (the contract under pin)."""
    from unittest.mock import MagicMock

    manager = MagicMock()
    manager._shared_meta_kv_repo = kv_repo
    manager._project_repository = SQLModelProjectRepository(engine)
    manager._blueprint_matcher = None
    # Keep the unrelated seams inert (POK needs an engine; rooms need a
    # room service; auto-load needs a clone service).
    manager._engine = None
    manager._room_chat_service = None
    manager._skill_injection_service = None
    manager._skill_clone_service = None
    return manager


def _agent_meta(*, holder: bool) -> SimpleNamespace:
    """Real-shaped agent metadata: the effective allow-list decides the gate.

    A holder names the ``shared_meta_kv`` category; a non-holder names an
    unrelated category only. Every other seam flag is inert so the assembly
    stays focused on the KV host.
    """
    return SimpleNamespace(
        id="leader",
        tools=SimpleNamespace(
            allow=["shared_meta_kv"] if holder else ["bash"], deny=None
        ),
        innate_skills=[],
        blueprint_inactive=True,
        context_injection=None,
        skill_injection=False,
    )


@pytest.fixture(autouse=True)
def _cold_seam_caches(monkeypatch: pytest.MonkeyPatch):
    """Cold caches + default switches for every test in this module."""
    monkeypatch.delenv("ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL", raising=False)
    monkeypatch.delenv("ENSEMBLE_AMBIENT_KV_FRESH", raising=False)
    cm._reset_ambient_kv_fresh_for_tests()
    _reset_kv_ambient_for_tests()
    yield
    cm._reset_ambient_kv_fresh_for_tests()
    _reset_kv_ambient_for_tests()


def _assemble(engine: Engine, kv_repo: _RecordingKVRepo, *, holder: bool) -> list:
    async def _run() -> list:
        persistent, ephemeral = await assemble_context_messages(
            instance_id=TREE_ROOT_ID,
            user_query="please summarize the council manifest",
            project_id=PROJECT_ID,
            agent_meta=_agent_meta(holder=holder),
            manager=_build_manager(engine, kv_repo),
            instance_repository=SQLModelInstanceRepository(engine),
            parent_id=None,
        )
        return list(persistent) + list(ephemeral)

    return asyncio.run(_run())


def _kv_blocks(result: list) -> list:
    return [
        m
        for m in result
        if m.additional_kwargs.get("context_kind") == CONTEXT_KIND_SHARED_META_KV
    ]


# ─── The pins ───────────────────────────────────────────────────────────────


def test_holder_gets_compact_block_with_stable_id_and_no_decoy_leak(
    engine: Engine,
) -> None:
    """Holder: block emitted, COMPACT render, ``kv:{context_key}`` id, no decoy."""
    _seed_project(engine)
    _seed_tree_root(engine)
    kv_repo = _RecordingKVRepo(engine)
    seeded = {"zeta_key": "z-value", "alpha_key": {"n": 1, "m": [2, 3]}}
    kv_repo.set_many(TREE_ROOT_ID, seeded)
    kv_repo.set_many(DECOY_PARTITION, {"decoy": DECOY_VALUE})

    result = _assemble(engine, kv_repo, holder=True)
    blocks = _kv_blocks(result)

    assert len(blocks) == 1, "holder must receive exactly one ambient KV block"
    msg = blocks[0]

    # The read really happened at the tree-root partition.
    assert kv_repo.reads == [TREE_ROOT_ID]

    # COMPACT render: sorted keys, no separators beyond ':' and ','.
    expected_body = json.dumps(seeded, sort_keys=True, separators=(",", ":"))
    assert msg.content == f"[SYSTEM CONTEXT: Shared Meta KV]\n\n{expected_body}"
    assert '", "' not in msg.content and '": ' not in msg.content, (
        "the KV body must be the compact render (no JSON whitespace)"
    )

    # Stable id: kv:{context_key} with the FULL resolved tree-root key.
    assert msg.id == f"kv:{TREE_ROOT_ID}"

    # The decoy partition never leaks into the block.
    assert DECOY_VALUE not in msg.content


def test_non_holder_gets_no_block_and_no_kv_read(engine: Engine) -> None:
    """Non-holder: no block AND no DB read (the fetch is skipped)."""
    _seed_project(engine)
    _seed_tree_root(engine)
    kv_repo = _RecordingKVRepo(engine)
    kv_repo.set_many(TREE_ROOT_ID, {SENTINEL_KEY: SENTINEL_VALUE})

    result = _assemble(engine, kv_repo, holder=False)

    assert _kv_blocks(result) == [], (
        "a non-holder of shared_meta_kv must not receive the ambient KV block"
    )
    assert kv_repo.reads == [], (
        "the fetched metadata feeds ONLY this block — a non-holder must "
        "skip the DB read too"
    )


def test_budget_renders_per_key_marker_and_omitted_tail_key(engine: Engine) -> None:
    """Budget: per-key truncation marker + ``_omitted_kv_keys`` tail key."""
    _seed_project(engine)
    _seed_tree_root(engine)
    kv_repo = _RecordingKVRepo(engine)

    # Each value serializes under the repo's 4096-char per-value bound but
    # over the render's per-key cap; four of them blow the section cap.
    big = "x" * (KV_RENDER_KEY_CAP_CHARS + 800)
    seeded = {f"heavy_{i}": big for i in range(4)}
    kv_repo.set_many(TREE_ROOT_ID, seeded)
    # Sanity: the set really is over the section budget before rendering.
    full = json.dumps(seeded, sort_keys=True, separators=(",", ":"))
    assert len(full) > KV_RENDER_SECTION_CAP_CHARS

    result = _assemble(engine, kv_repo, holder=True)
    blocks = _kv_blocks(result)
    assert len(blocks) == 1
    content = blocks[0].content

    # Per-key cap fired: the truncation marker is visible. The payload is
    # json.dumps-ed with ensure_ascii=True, so the marker's non-ASCII glyph
    # arrives escaped — derive the escaped prefix from the constant.
    marker_prefix = json.dumps(
        KV_RENDER_TRUNCATION_MARKER.split("{omitted}")[0]
    )[1:-1]
    assert marker_prefix in content, (
        "a per-key capped value must carry the truncation marker"
    )
    # Section cap fired: the omitted-key tail key is rendered …
    assert KV_RENDER_OMITTED_TAIL_KEY in content
    # … and at least one seeded key was actually shed.
    assert any(f"heavy_{i}" not in content for i in range(4))

    # The emitted body stays parseable compact JSON after the block header.
    body = content.split("\n\n", 1)[1]
    parsed = json.loads(body.replace("\\u0026", "&").replace("\\u003c", "<").replace("\\u003e", ">"))
    assert KV_RENDER_OMITTED_TAIL_KEY in parsed
    assert parsed[KV_RENDER_OMITTED_TAIL_KEY] >= 1
