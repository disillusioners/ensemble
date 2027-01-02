"""SONIC pack-owned probe — the board quick-reference pointers.

SONIC-TESTER-AUTHORED (not the developer's). It does NOT reuse the
developer's fixtures or their assertions: it builds its OWN engine, its
OWN ``BoardService`` and the REAL board tools, and drives the whole
chain tool -> service -> SQLite -> read-back.

The six behaviours the commission names:
  (1) create WITH both IDs
  (2) create with BOTH EMPTY  (must SUCCEED — empty is legal)
  (3) update WITH IDs
  (4) update with an EMPTY value (must NOT error — clears the pointer)
  (5) read-back through board_list AND board_get (both fields present)
  (6) linked_job_ids still grow-only and unchanged by the quick-refs

Plus: the columns are NULL-able at the DATABASE level.

FENCE: no daemon boot, no live DB, no network. pytest ``tmp_path`` only.
Every path is derived from ``tmp_path`` — never a HOME-derived or
live-shaped path.

THE BINDING PROOF (LEG 0) is in-process and MANDATORY: pytest's default
import mode inserts THIS FILE's own directory at ``sys.path[0]``, so a
pack file living in a FOREIGN tree can silently rebind ``daemon`` to
that foreign tree. The pack runs with ``--import-mode=importlib`` AND
this node proves the binding.
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

CALLER = "inst-sonic-caller"
AGENT = "ari"

#: The tree under test — the pack exports this; the node asserts the
#: in-process ``daemon`` binding matches it.
SONIC_TREE = os.environ.get("SONIC_TREE_UNDER_TEST", "")


@pytest.fixture
def real_service(tmp_path):
    eng = create_engine(
        f"sqlite:///{tmp_path / 'sonic_board.db'}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(eng, "connect")
    def _fk(dbapi_conn, _rec):  # pragma: no cover
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    SQLModel.metadata.create_all(eng)
    from daemon.services.board_service import BoardService

    svc = BoardService(eng)
    yield svc
    eng.dispose()


@pytest.fixture
def real_tools(real_service):
    from daemon.tools.board_tools import create_board_tools

    tools = create_board_tools(
        real_service,
        current_instance_id=CALLER,
        agent_id=AGENT,
    )
    return {t.name: t for t in tools}


# ── LEG 0 — the BINDING PROOF ────────────────────────────────────────────


def test_leg0_the_import_binds_to_the_tree_under_test():
    import daemon
    from daemon.services import board_service
    from daemon.tools import board_tools

    for name, mod in (
        ("daemon", daemon),
        ("daemon.services.board_service", board_service),
        ("daemon.tools.board_tools", board_tools),
    ):
        p = os.path.realpath(mod.__file__)
        print(f"\nBINDING {name} = {p}")
        if SONIC_TREE:
            assert p.startswith(os.path.realpath(SONIC_TREE)), (
                f"WRONG TREE for {name}: {p} is not under {SONIC_TREE}"
            )


def _unwrap(res):
    """A langchain @tool returns the raw value for a plain dict payload."""
    if isinstance(res, dict):
        return res
    if isinstance(res, dict) and "output" in res:
        return res["output"]
    return res


# ── (1) create WITH both IDs ─────────────────────────────────────────────


def test_01_create_with_both_ids_stores_and_returns_them(real_tools):
    out = _unwrap(
        real_tools["board_create"].invoke(
            {
                "title": "sonic create with ids",
                "quick_ref_job_id": "job-abc",
                "quick_ref_instance_id": "inst-xyz",
            }
        )
    )
    assert out["quick_ref_job_id"] == "job-abc", out
    assert out["quick_ref_instance_id"] == "inst-xyz", out

    got = _unwrap(real_tools["board_get"].invoke({"id": out["id"]}))
    assert got["quick_ref_job_id"] == "job-abc", got
    assert got["quick_ref_instance_id"] == "inst-xyz", got


# ── (2) create with BOTH EMPTY must SUCCEED ──────────────────────────────


def test_02_create_with_both_empty_succeeds_and_stores_null(real_tools):
    out = _unwrap(
        real_tools["board_create"].invoke(
            {
                "title": "sonic create with empty ids",
                "quick_ref_job_id": "",
                "quick_ref_instance_id": "",
            }
        )
    )
    assert out.get("error") is None, out
    assert out["quick_ref_job_id"] is None, out
    assert out["quick_ref_instance_id"] is None, out

    got = _unwrap(real_tools["board_get"].invoke({"id": out["id"]}))
    assert got["quick_ref_job_id"] is None, got
    assert got["quick_ref_instance_id"] is None, got


def test_02b_create_with_whitespace_only_ids_succeeds(real_tools):
    out = _unwrap(
        real_tools["board_create"].invoke(
            {
                "title": "sonic create with ws ids",
                "quick_ref_job_id": "   ",
                "quick_ref_instance_id": "\t\n ",
            }
        )
    )
    assert out.get("error") is None, out
    assert out["quick_ref_job_id"] is None, out
    assert out["quick_ref_instance_id"] is None, out


# ── (3) update WITH IDs ──────────────────────────────────────────────────


def test_03_update_with_ids_sets_them(real_tools):
    created = _unwrap(real_tools["board_create"].invoke({"title": "sonic update target"}))
    out = _unwrap(
        real_tools["board_update"].invoke(
            {
                "id": created["id"],
                "quick_ref_job_id": "job-111",
                "quick_ref_instance_id": "inst-222",
            }
        )
    )
    assert out.get("error") is None, out
    assert out["quick_ref_job_id"] == "job-111", out
    assert out["quick_ref_instance_id"] == "inst-222", out

    got = _unwrap(real_tools["board_get"].invoke({"id": created["id"]}))
    assert got["quick_ref_job_id"] == "job-111", got
    assert got["quick_ref_instance_id"] == "inst-222", got


# ── (4) update with an EMPTY value must NOT error; it CLEARS ─────────────


def test_04_update_with_empty_value_clears_and_does_not_error(real_tools):
    created = _unwrap(
        real_tools["board_create"].invoke(
            {
                "title": "sonic clear target",
                "quick_ref_job_id": "job-to-clear",
                "quick_ref_instance_id": "inst-to-clear",
            }
        )
    )
    assert created["quick_ref_job_id"] == "job-to-clear"

    out = _unwrap(
        real_tools["board_update"].invoke(
            {"id": created["id"], "quick_ref_job_id": "", "quick_ref_instance_id": ""}
        )
    )
    assert out.get("error") is None, out
    assert out["quick_ref_job_id"] is None, out
    assert out["quick_ref_instance_id"] is None, out

    got = _unwrap(real_tools["board_get"].invoke({"id": created["id"]}))
    assert got["quick_ref_job_id"] is None, got
    assert got["quick_ref_instance_id"] is None, got


def test_04b_update_omitting_the_fields_leaves_them_unchanged(real_tools):
    created = _unwrap(
        real_tools["board_create"].invoke(
            {
                "title": "sonic omit target",
                "quick_ref_job_id": "job-keep",
                "quick_ref_instance_id": "inst-keep",
            }
        )
    )
    out = _unwrap(
        real_tools["board_update"].invoke({"id": created["id"], "status": "in_progress"})
    )
    assert out.get("error") is None, out
    assert out["quick_ref_job_id"] == "job-keep", out
    assert out["quick_ref_instance_id"] == "inst-keep", out


# ── (5) read-back through board_list AND board_get ───────────────────────


def test_05_read_back_through_board_list_and_board_get(real_tools):
    created = _unwrap(
        real_tools["board_create"].invoke(
            {
                "title": "sonic readback",
                "quick_ref_job_id": "job-l",
                "quick_ref_instance_id": "inst-l",
            }
        )
    )
    listed = _unwrap(real_tools["board_list"].invoke({}))
    items = listed["items"] if isinstance(listed, dict) else listed
    match = [i for i in items if i["id"] == created["id"]]
    assert match, f"created item not in board_list payload: {listed!r}"
    assert match[0]["quick_ref_job_id"] == "job-l", match[0]
    assert match[0]["quick_ref_instance_id"] == "inst-l", match[0]

    got = _unwrap(real_tools["board_get"].invoke({"id": created["id"]}))
    assert got["quick_ref_job_id"] == "job-l", got
    assert got["quick_ref_instance_id"] == "inst-l", got


def test_05b_both_fields_are_present_in_every_payload_even_when_unset(real_tools):
    created = _unwrap(real_tools["board_create"].invoke({"title": "sonic unset"}))
    for name, payload in (
        ("board_get", _unwrap(real_tools["board_get"].invoke({"id": created["id"]}))),
        ("board_list", _unwrap(real_tools["board_list"].invoke({}))),
    ):
        blob = str(payload)
        assert "quick_ref_job_id" in blob, name
        assert "quick_ref_instance_id" in blob, name


# ── (6) linked_job_ids stays grow-only and untouched ─────────────────────


def test_06_linked_job_ids_are_grow_only_and_untouched_by_the_quick_refs(real_tools):
    created = _unwrap(
        real_tools["board_create"].invoke(
            {
                "title": "sonic linked list",
                "quick_ref_job_id": "job-q",
                "quick_ref_instance_id": "inst-q",
            }
        )
    )
    assert created["linked_job_ids"] == [], created

    _unwrap(
        real_tools["board_update"].invoke(
            {"id": created["id"], "quick_ref_job_id": "job-q2"}
        )
    )
    got = _unwrap(real_tools["board_get"].invoke({"id": created["id"]}))
    assert got["linked_job_ids"] == [], got
    assert got["quick_ref_job_id"] == "job-q2", got

    _unwrap(
        real_tools["board_update"].invoke(
            {"id": created["id"], "add_job_id": "job-linked-1"}
        )
    )
    got = _unwrap(real_tools["board_get"].invoke({"id": created["id"]}))
    assert got["linked_job_ids"] == ["job-linked-1"], got

    _unwrap(
        real_tools["board_update"].invoke(
            {"id": created["id"], "add_job_id": "job-linked-2"}
        )
    )
    got = _unwrap(real_tools["board_get"].invoke({"id": created["id"]}))
    assert got["linked_job_ids"] == ["job-linked-1", "job-linked-2"], got
    assert got["quick_ref_job_id"] == "job-q2", got


def test_06b_a_quick_ref_value_is_never_appended_to_the_linked_list(real_tools):
    created = _unwrap(
        real_tools["board_create"].invoke(
            {
                "title": "sonic not-a-list",
                "quick_ref_job_id": "job-not-linked",
                "quick_ref_instance_id": "inst-not-linked",
            }
        )
    )
    got = _unwrap(real_tools["board_get"].invoke({"id": created["id"]}))
    assert "job-not-linked" not in (got["linked_job_ids"] or []), got
    assert "inst-not-linked" not in (got["linked_job_ids"] or []), got


# ── the service layer directly (no tool wrapper) ─────────────────────────


def test_07_service_layer_directly_same_contract(real_service):
    item = real_service.create_item(
        title="sonic svc create",
        quick_ref_job_id="svc-job",
        quick_ref_instance_id="svc-inst",
        created_by_instance=CALLER,
    )
    assert item["quick_ref_job_id"] == "svc-job"
    assert item["quick_ref_instance_id"] == "svc-inst"

    empty = real_service.create_item(
        title="sonic svc create empty",
        quick_ref_job_id="",
        quick_ref_instance_id="",
        created_by_instance=CALLER,
    )
    assert empty["quick_ref_job_id"] is None
    assert empty["quick_ref_instance_id"] is None

    upd = real_service.update_item(
        item_id=empty["id"],
        quick_ref_job_id="svc-set",
        quick_ref_instance_id="svc-set-i",
        author_instance=CALLER,
    )
    assert upd["quick_ref_job_id"] == "svc-set"
    assert upd["quick_ref_instance_id"] == "svc-set-i"

    cleared = real_service.update_item(
        item_id=empty["id"],
        quick_ref_job_id="",
        quick_ref_instance_id="",
        author_instance=CALLER,
    )
    assert cleared["quick_ref_job_id"] is None
    assert cleared["quick_ref_instance_id"] is None

    fetched = real_service.get_item(item_id=empty["id"])
    assert fetched["quick_ref_job_id"] is None
    listed = real_service.list_items()
    assert any(i["id"] == empty["id"] for i in listed["items"])


def test_08_the_columns_are_null_able_at_the_database_level(real_service):
    """A NULL value must be storable — not coerced to '' or dropped."""
    item = real_service.create_item(
        title="sonic null col",
        quick_ref_job_id=None,
        quick_ref_instance_id=None,
        created_by_instance=CALLER,
    )
    with real_service._engine.connect() as conn:  # noqa: SLF001
        row = conn.execute(
            text(
                "SELECT quick_ref_job_id, quick_ref_instance_id "
                "FROM board_items WHERE id = :i"
            ),
            {"i": item["id"]},
        ).fetchone()
    assert row is not None
    assert row[0] is None, f"expected SQL NULL, got {row[0]!r}"
    assert row[1] is None, f"expected SQL NULL, got {row[1]!r}"
