"""Path-hint pack — the bash-spawn SIBLING table ``bash_spawn_path_hints``
(disk-watchdog v2.1, requirement A — the storage leg).

Pins:

* **Extractor matrix** (:func:`extract_path_hints`, pure, never raises):
  env-assignment values dropped (``FOO=/tmp/x``, ``env FOO=/tmp/x cmd``,
  quoted assignment), non-/tmp tokens dropped (``/var/tmp/x``, ``/home/…``,
  ``~/x``, relative), bare ``/tmp`` dropped, ``/tmp/../etc`` escape rejected
  AFTER normalization, quoted-with-whitespace choice documented, trailing
  punctuation stripped, >256-char token dropped (256 kept), 17 distinct →
  first 16, list-form command, cwd rules, weird input never raises.
* **Repository**: ``insert_open_row`` with hints writes BOTH rows in ONE
  commit (same tracking_id / instance_id / created_at; atomic — a hint
  failure lands neither row); no hints + no cwd ⇒ no hint row;
  ``list_recent_hints`` newest-first + limit; ``prune_hints_older_than``
  deletes only old rows; ``prune_reaped_older_than`` ALSO prunes hints.
* **Read API**: :func:`load_recent_hints` engine path returns
  ``list[str]`` hints newest-first; a manager repository wins; a broken
  engine ⇒ ``[]`` + WARNING; :func:`parse_hints` decode rules.
* **3-site lockstep**: model index names == SQLite-created index names ==
  the ``.sql`` migration's names (byte-identical).
* **Bash seam wiring**: the REAL bash tool writes the hint row next to the
  spawn row (a ``/tmp`` token in the command ⇒ one hint row; a command
  without /tmp ⇒ spawn row only; an env VALUE never lands in the hints).

Self-contained in-memory SQLite (StaticPool) per the
tests/repositories conftest convention.
"""

from __future__ import annotations

import importlib
import logging
import os
import re
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from daemon.repositories.bash_spawn import (
    IDX_PATH_HINT_CREATED_AT,
    UQ_PATH_HINT_TRACKING_ID,
    BashSpawnPathHint,
    BashSpawnRecord,
    BashSpawnRepository,
    extract_path_hints,
    load_recent_hints,
    parse_hints,
)
from daemon.services.bash_spawn_reaper import (
    ENV_KILL_SWITCH,
    CURRENT_BOOT_ID,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION = (
    REPO_ROOT
    / "daemon"
    / "migrations"
    / "versions"
    / "20261220_120000_create_bash_spawn_path_hints.sql"
)
HINTS_LOGGER = "daemon.repositories.bash_spawn.path_hints"


def _make_engine() -> Engine:
    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(eng, "connect")
    def _pragma(dbapi_conn, _record):  # noqa: ANN001
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    return eng


@pytest.fixture
def engine() -> Engine:
    eng = _make_engine()
    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def repo(engine: Engine) -> BashSpawnRepository:
    return BashSpawnRepository(engine=engine)


def _fields(tracking: str, created_at: str = "2026-12-20T10:00:00+00:00", **over) -> dict:
    fields = dict(
        pid=101,
        pgid=101,
        start_time=12345,
        tracking_id=tracking,
        instance_id="inst-a",
        command_sanitized="sleep 30",
        boot_id=CURRENT_BOOT_ID,
        daemon_pid=4242,
        created_at=created_at,
    )
    fields.update(over)
    return fields


def _hint_rows(repo: BashSpawnRepository) -> list[BashSpawnPathHint]:
    with Session(repo.engine) as session:
        from sqlmodel import select

        return list(session.exec(select(BashSpawnPathHint)).all())


def _spawn_count(repo: BashSpawnRepository) -> int:
    with Session(repo.engine) as session:
        from sqlmodel import select, func

        return session.exec(select(func.count()).select_from(BashSpawnRecord)).one()


# ── extractor ───────────────────────────────────────────────────────────────


class TestExtractorMatrix:
    """Per-token rules — the privacy fence is the assertion."""

    @pytest.mark.parametrize(
        "command, expected",
        [
            # env-assignment shaped tokens are dropped — the VALUE is never a hint
            ("FOO=/tmp/x", []),
            ("env FOO=/tmp/x cmd", []),
            ("env FOO=/tmp/x OPENAI_API_KEY=/tmp/secret /tmp/real", ["/tmp/real"]),
            ('"FOO=/tmp/x" cmd', []),  # quoted assignment: shape shows after the quote strip
            ("_A1=/tmp/x cmd", []),
            # non-/tmp tokens
            ("/var/tmp/x", []),
            ("/home/u/x", []),
            ("~/x", []),
            ("tmp/x", []),
            ("$HOME/x", []),
            ("/tmpx/y", []),
            ("/TMP/x", []),  # case-sensitive: not the /tmp tree
            # bare /tmp is NOT a hint (also after normalization)
            ("cd /tmp", []),
            ("ls /tmp/", []),
            ("ls /tmp/.", []),
            # escape rejected AFTER normalization
            ("cat /tmp/../etc/passwd", []),
            ("cat /tmp/x/../../etc/shadow", []),
            ("/tmp/..", []),
            ("/tmp/../", []),
            # trailing punctuation stripped
            ("touch /tmp/x;", ["/tmp/x"]),
            ("ls /tmp/y)", ["/tmp/y"]),
            ("ls /tmp/y] /tmp/z} /tmp/w,", ["/tmp/y", "/tmp/z", "/tmp/w"]),
            ("cd /tmp/d:", ["/tmp/d"]),
            ("'/tmp/q'", ["/tmp/q"]),
            ('"/tmp/dq"', ["/tmp/dq"]),
            ('"/tmp/dq";', ["/tmp/dq"]),
            ("'/tmp/sq';", ["/tmp/sq"]),
            # leading characters are never stripped (redirection / flag forms)
            (">/tmp/out", []),
            ("echo hi >/tmp/out", []),
            ("--flag=/tmp/x", []),
            # normalization
            ("/tmp/./a//b/", ["/tmp/a/b"]),
            ("/tmp/x/../y", ["/tmp/y"]),
            # dedupe, order-preserving
            ("/tmp/b /tmp/a /tmp/b /tmp/a /tmp/c", ["/tmp/b", "/tmp/a", "/tmp/c"]),
            ("/tmp/a/ /tmp/a", ["/tmp/a"]),
            # nothing to attribute
            ("echo hi", []),
            ("", []),
            ("   ", []),
            # a path with '=' in it is still a path (only NAME= tokens are env-shaped)
            ("/tmp/x=1", ["/tmp/x=1"]),
        ],
    )
    def test_matrix(self, command: str, expected: list[str]) -> None:
        hints, cwd = extract_path_hints(command)
        assert hints == expected
        assert cwd is None

    def test_quoted_path_with_internal_whitespace_first_segment_kept(self) -> None:
        """DOCUMENTED CHOICE: the string form is whitespace-split (no shell
        parsing), so ``"/tmp/a b"`` yields ``"/tmp/a`` + ``b"`` → the first
        segment ``/tmp/a`` is the hint (still a correct /tmp prefix for
        attribution); ``b"`` is dropped. List form applies the SAME rule
        (every item is whitespace-split too)."""
        hints, _ = extract_path_hints('ls "/tmp/a b"')
        assert hints == ["/tmp/a"]
        hints, _ = extract_path_hints(["ls", '"/tmp/a b"'])
        assert hints == ["/tmp/a"]

    def test_token_over_256_chars_dropped_not_truncated(self) -> None:
        long_tok = "/tmp/" + "a" * 252  # 257 chars
        assert len(long_tok) == 257
        hints, _ = extract_path_hints(f"cat {long_tok} /tmp/after")
        assert hints == ["/tmp/after"]

    def test_token_exactly_256_chars_kept(self) -> None:
        tok = "/tmp/" + "a" * 251  # 256 chars
        assert len(tok) == 256
        hints, _ = extract_path_hints(tok)
        assert hints == [tok]

    def test_seventeen_distinct_keeps_first_sixteen(self) -> None:
        toks = [f"/tmp/t{i:02d}" for i in range(17)]
        hints, _ = extract_path_hints(" ".join(toks))
        assert hints == toks[:16]
        assert len(hints) == 16

    def test_cap_counts_distinct_not_raw_tokens(self) -> None:
        """17 raw tokens but only 16 distinct ⇒ all 16 distinct kept."""
        toks = [f"/tmp/d{i:02d}" for i in range(16)]
        hints, _ = extract_path_hints(" ".join(toks + ["/tmp/d00"]))
        assert hints == toks

    def test_list_form_command(self) -> None:
        hints, _ = extract_path_hints(
            ["tar", "-xf", "/tmp/arch.tar.gz", "-C", "/tmp/out", "K=/tmp/envval", "/tmp/out;"]
        )
        assert hints == ["/tmp/arch.tar.gz", "/tmp/out"]
        # the list form ALSO whitespace-splits every item (identical pipeline
        # as the string form): a bare-path item passes unchanged, an item
        # with internal whitespace yields its first segment.
        hints, _ = extract_path_hints(["/tmp/bare"])
        assert hints == ["/tmp/bare"]
        hints, _ = extract_path_hints(["/tmp/a b"])
        assert hints == ["/tmp/a"]

    def test_list_form_drops_non_str_items(self) -> None:
        hints, _ = extract_path_hints(["/tmp/a", 1, None, b"/tmp/bytes", 3.5, {"k": "v"}])
        assert hints == ["/tmp/a"]

    def test_bytes_command_decoded(self) -> None:
        hints, _ = extract_path_hints(b"cat /tmp/b1 K=/tmp/env /tmp/b2")
        assert hints == ["/tmp/b1", "/tmp/b2"]

    def test_tuple_command(self) -> None:
        hints, _ = extract_path_hints(("/tmp/t1", "/tmp/t2"))
        assert hints == ["/tmp/t1", "/tmp/t2"]

    @pytest.mark.parametrize(
        "weird",
        [None, 123, 3.5, True, {"k": "v"}, {"a"}, object(), bytearray(b"/tmp/ba")],
    )
    def test_never_raises_on_weird_input(self, weird: Any) -> None:
        hints, cwd = extract_path_hints(weird, weird)
        assert isinstance(hints, list)
        assert isinstance(cwd, (str, type(None)))
        if isinstance(weird, bytearray):
            assert hints == ["/tmp/ba"]  # decoded like bytes

    def test_returns_tuple_shape(self) -> None:
        out = extract_path_hints("x")
        assert isinstance(out, tuple) and len(out) == 2

    def test_os_path_normpath_failure_never_raises(self, monkeypatch) -> None:
        """A normpath failure (e.g. embedded NUL on some platforms) drops
        the token instead of raising."""

        def _boom(_p):  # noqa: ANN001
            raise ValueError("boom")

        monkeypatch.setattr(
            "daemon.repositories.bash_spawn.path_hints.os.path.normpath", _boom
        )
        hints, cwd = extract_path_hints("/tmp/a /tmp/b", "/tmp/wd")
        assert hints == []
        assert cwd is None


class TestExtractorCwd:
    """cwd: ONLY an absolute, normalized path strictly under /tmp/ is kept."""

    @pytest.mark.parametrize(
        "cwd, expected",
        [
            ("/tmp/wd", "/tmp/wd"),
            ("/tmp/wd/", "/tmp/wd"),
            ("/tmp//a//b/.", "/tmp/a/b"),
            ("/tmp", None),  # bare /tmp: not under /tmp/
            ("/tmp/", None),
            ("/tmp/.", None),
            ("/tmp/../home/u", None),  # escape → outside /tmp → None
            ("/var/tmp/x", None),
            ("/home/u/proj", None),
            ("~/x", None),
            ("relative/tmp", None),
            ("", None),
            (None, None),
            (123, None),
            (b"/tmp/bytes", None),
        ],
    )
    def test_cwd_rules(self, cwd: Any, expected: str | None) -> None:
        hints, out_cwd = extract_path_hints("echo hi", cwd)
        assert hints == []
        assert out_cwd == expected

    def test_cwd_and_hints_are_independent(self) -> None:
        hints, cwd = extract_path_hints("echo /tmp/p", "/home/u")
        assert hints == ["/tmp/p"]
        assert cwd is None


class TestExtractorListFormScriptSplit:
    """List-form argv: EVERY item is whitespace-split too — a ``sh -c
    "<script>"`` item's script is tokenized, so list-form spawns are
    attributable (the requirement-A class). The fence is unchanged."""

    def test_sh_c_script_is_tokenized(self) -> None:
        hints, cwd = extract_path_hints(
            ["/bin/sh", "-c", "cat /tmp/list.txt"], cwd=None
        )
        assert hints == ["/tmp/list.txt"]
        assert cwd is None

    def test_env_assignment_item_still_dropped(self) -> None:
        hints, _ = extract_path_hints(
            ["env", "FOO=/tmp/secret.csv", "tar", "cf", "/tmp/out.tar"]
        )
        assert hints == ["/tmp/out.tar"]
        assert "/tmp/secret.csv" not in hints

    def test_script_escape_and_foreign_tree_dropped(self) -> None:
        hints, _ = extract_path_hints(
            ["sh", "-c", "cat /tmp/../etc/passwd /var/tmp/x"]
        )
        assert hints == []

    def test_script_env_value_not_a_hint(self) -> None:
        hints, _ = extract_path_hints(
            ["bash", "-c", "echo OPENAI_API_KEY=sk-live; cp /tmp/a /tmp/b"]
        )
        assert hints == ["/tmp/a", "/tmp/b"]
        assert not any("sk-live" in h for h in hints)

    @pytest.mark.parametrize(
        "cwd, expected",
        [("/tmp/wd", "/tmp/wd"), ("/var/tmp", None), ("/tmp", None), (None, None)],
    )
    def test_list_form_cwd_rules(self, cwd: str | None, expected: str | None) -> None:
        hints, out_cwd = extract_path_hints(["sh", "-c", "cat /tmp/list.txt"], cwd)
        assert hints == ["/tmp/list.txt"]
        assert out_cwd == expected

    def test_script_quotes_punct_dedupe_and_cap_across_items(self) -> None:
        hints, _ = extract_path_hints(
            ["bash", "-c", "touch /tmp/x; echo '/tmp/y' /tmp/x /tmp/z)"]
        )
        assert hints == ["/tmp/x", "/tmp/y", "/tmp/z"]
        # cap still counts DISTINCT tokens across the whole argv
        script = " ".join(f"/tmp/c{i:02d}" for i in range(17))
        hints, _ = extract_path_hints(["bash", "-c", script, "/tmp/c00"])
        assert hints == [f"/tmp/c{i:02d}" for i in range(16)]

    def test_non_str_items_still_dropped_in_list_form(self) -> None:
        hints, _ = extract_path_hints(["sh", "-c", "cat /tmp/a", 7, None, b"/tmp/b"])
        assert hints == ["/tmp/a"]


# ── parse_hints ─────────────────────────────────────────────────────────────


class TestParseHints:
    def test_list_passes_through_as_copy(self) -> None:
        raw = ["/tmp/a", "/tmp/b"]
        out = parse_hints(raw)
        assert out == raw
        assert out is not raw

    def test_list_drops_non_str_items(self) -> None:
        assert parse_hints(["/tmp/a", 7, None, b"/tmp/b"]) == ["/tmp/a"]

    def test_json_string_decodes(self) -> None:
        assert parse_hints('["/tmp/a", "/tmp/b"]') == ["/tmp/a", "/tmp/b"]
        assert parse_hints("[]") == []

    def test_json_bytes_decode(self) -> None:
        assert parse_hints(b'["/tmp/a"]') == ["/tmp/a"]

    @pytest.mark.parametrize("raw", [None, 3, 3.5, {"a": 1}, "{bad", "[1, 2", "not json", ""])
    def test_failure_yields_empty_list(self, raw: Any) -> None:
        assert parse_hints(raw) == []

    def test_object_never_raises(self) -> None:
        assert parse_hints(object()) == []


# ── repository ──────────────────────────────────────────────────────────────


class TestInsertOpenRowWritesHintSibling:
    def test_both_rows_same_keys_and_created_at(self, repo) -> None:
        created = "2026-12-20T10:00:00.123456+00:00"
        row = repo.insert_open_row(
            **_fields("a" * 32, created_at=created),
            path_hints=["/tmp/x", "/tmp/y"],
            cwd="/tmp/wd",
        )
        assert row.id is not None
        assert row.reaped_at is None
        hints = _hint_rows(repo)
        assert len(hints) == 1
        h = hints[0]
        assert h.tracking_id == row.tracking_id == "a" * 32
        assert h.instance_id == row.instance_id == "inst-a"
        assert h.created_at == row.created_at == created
        assert h.cwd == "/tmp/wd"
        assert h.path_hints == ["/tmp/x", "/tmp/y"]
        assert isinstance(h.path_hints, list)
        assert all(isinstance(p, str) for p in h.path_hints)

    def test_cwd_only_writes_hint_row_with_empty_list(self, repo) -> None:
        repo.insert_open_row(**_fields("b" * 32), path_hints=[], cwd="/tmp/wd")
        hints = _hint_rows(repo)
        assert len(hints) == 1
        assert hints[0].path_hints == []
        assert hints[0].cwd == "/tmp/wd"

    def test_no_hints_no_cwd_writes_no_hint_row(self, repo) -> None:
        repo.insert_open_row(**_fields("c" * 32))
        repo.insert_open_row(**_fields("d" * 32), path_hints=None, cwd=None)
        repo.insert_open_row(**_fields("e" * 32), path_hints=[], cwd=None)
        repo.insert_open_row(**_fields("f" * 32), path_hints=[], cwd="")
        assert _hint_rows(repo) == []
        assert _spawn_count(repo) == 4

    def test_record_instance_form_carries_hints(self, repo) -> None:
        record = BashSpawnRecord(
            **_fields("9" * 32, created_at="2026-12-20T12:00:00+00:00")
        )
        repo.insert_open_row(record, path_hints=["/tmp/r"], cwd=None)
        hints = _hint_rows(repo)
        assert len(hints) == 1
        assert hints[0].tracking_id == "9" * 32
        assert hints[0].created_at == "2026-12-20T12:00:00+00:00"
        assert hints[0].cwd is None
        assert hints[0].path_hints == ["/tmp/r"]

    def test_spawn_row_is_unchanged_by_hints(self, repo) -> None:
        """The registry row's own columns are exactly what they were —
        the hint data lives ONLY in the sibling table."""
        plain = repo.insert_open_row(**_fields("1" * 32))
        with_hints = repo.insert_open_row(
            **_fields("2" * 32), path_hints=["/tmp/h"], cwd="/tmp/c"
        )
        assert {
            k: v for k, v in plain.model_dump().items() if k != "id" and k != "tracking_id"
        } == {
            k: v
            for k, v in with_hints.model_dump().items()
            if k != "id" and k != "tracking_id"
        }
        assert not hasattr(with_hints, "path_hints")
        assert not hasattr(with_hints, "cwd")
        assert "path_hints" not in BashSpawnRecord.model_fields
        assert "cwd" not in BashSpawnRecord.model_fields

    def test_one_commit_atomic_hint_failure_lands_neither_row(self, repo) -> None:
        """SAME transaction: a duplicate tracking_id on the hint row (unique
        index) aborts the commit — the spawn row of the SECOND insert is
        NOT written either."""
        first = repo.insert_open_row(
            **_fields("5" * 32), path_hints=["/tmp/first"], cwd=None
        )
        assert first.id is not None
        with pytest.raises(IntegrityError):
            repo.insert_open_row(
                **_fields("5" * 32, pid=202, pgid=202),
                path_hints=["/tmp/second"],
                cwd=None,
            )
        assert _spawn_count(repo) == 1
        assert [h.path_hints for h in _hint_rows(repo)] == [["/tmp/first"]]

    def test_insert_without_hints_keeps_registry_contract(self, repo) -> None:
        """The pre-existing registry contract is untouched when no hints
        are passed: one open row, listed by instance."""
        row = repo.insert_open_row(**_fields("3" * 32))
        rows = repo.list_open_by_instance("inst-a")
        assert [r.tracking_id for r in rows] == [row.tracking_id]


class TestListRecentHints:
    def test_newest_first_and_limit(self, repo) -> None:
        stamps = [
            ("2026-12-20T10:00:00+00:00", "1" * 32),
            ("2026-12-20T12:00:00+00:00", "2" * 32),
            ("2026-12-20T11:00:00+00:00", "3" * 32),
        ]
        for created, tracking in stamps:  # inserted oldest-first-ish, unordered
            repo.insert_open_row(
                **_fields(tracking, created_at=created), path_hints=[f"/tmp/{tracking[0]}"]
            )
        rows = repo.list_recent_hints()
        assert [r.tracking_id for r in rows] == ["2" * 32, "3" * 32, "1" * 32]
        assert [r.path_hints for r in rows] == [["/tmp/2"], ["/tmp/3"], ["/tmp/1"]]
        assert repo.list_recent_hints(limit=2) == rows[:2]
        assert [r.tracking_id for r in repo.list_recent_hints(limit=1)] == ["2" * 32]
        assert repo.list_recent_hints(limit=0) == []

    def test_default_limit_1000(self, repo) -> None:
        for i in range(1001):
            repo.insert_open_row(
                **_fields(f"{i:032d}", created_at=f"2026-12-20T10:{i // 60:02d}:{i % 60:02d}+00:00"),
                path_hints=[],
                cwd="/tmp/wd",
            )
        assert len(repo.list_recent_hints()) == 1000

    def test_empty_table(self, repo) -> None:
        assert repo.list_recent_hints() == []


class TestHintRetentionPrune:
    def _backdate(self, repo: BashSpawnRepository, tracking: str, created: str) -> None:
        with Session(repo.engine) as session:
            from sqlmodel import select

            row = session.exec(
                select(BashSpawnPathHint).where(
                    BashSpawnPathHint.tracking_id == tracking
                )
            ).one()
            row.created_at = created
            session.add(row)
            session.commit()

    def test_prune_hints_deletes_only_old_rows(self, repo) -> None:
        repo.insert_open_row(**_fields("a" * 32), path_hints=["/tmp/old"], cwd=None)
        repo.insert_open_row(**_fields("b" * 32), path_hints=["/tmp/new"], cwd=None)
        self._backdate(repo, "a" * 32, "2026-09-01T00:00:00+00:00")

        assert repo.prune_hints_older_than(days=30) == 1
        assert [h.tracking_id for h in _hint_rows(repo)] == ["b" * 32]
        # the registry rows are NOT touched by the hint prune
        assert _spawn_count(repo) == 2

    def test_prune_hints_zero_when_nothing_eligible(self, repo) -> None:
        repo.insert_open_row(**_fields("c" * 32), path_hints=["/tmp/fresh"], cwd=None)
        assert repo.prune_hints_older_than(days=30) == 0

    def test_prune_reaped_also_prunes_hints(self, repo) -> None:
        """The boot-reconcile / retention-sweep prune of REAPED registry
        rows also prunes old hints (bounded retention) — and its return
        value stays the REAPED-row count (the callers log it as such)."""
        old_hint = repo.insert_open_row(**_fields("d" * 32), path_hints=["/tmp/old"], cwd=None)
        repo.mark_reaped(old_hint.id, "shutdown@1", None)
        self._backdate(repo, "d" * 32, "2026-09-01T00:00:00+00:00")
        fresh_hint = repo.insert_open_row(
            **_fields("e" * 32), path_hints=["/tmp/fresh"], cwd=None
        )
        # a hint row whose registry row is already gone is still prunable by age
        repo.insert_open_row(**_fields("f" * 32), path_hints=["/tmp/orphan-old"], cwd=None)
        self._backdate(repo, "f" * 32, "2026-08-01T00:00:00+00:00")
        with Session(repo.engine) as session:
            persisted = session.get(BashSpawnRecord, old_hint.id)
            assert persisted is not None
            persisted.reaped_at = "2026-09-01T00:00:00+00:00"
            session.add(persisted)
            session.commit()

        assert repo.prune_reaped_older_than(days=30) == 1  # reaped rows only
        assert [h.tracking_id for h in _hint_rows(repo)] == ["e" * 32]
        assert _hint_rows(repo)[0].path_hints == ["/tmp/fresh"]
        assert _spawn_count(repo) == 2  # open rows untouched

    def test_prune_reaped_with_no_hints_table_rows_is_a_noop(self, repo) -> None:
        row = repo.insert_open_row(**_fields("7" * 32))
        assert repo.prune_reaped_older_than(days=30) == 0
        assert [r.id for r in repo.list_open_by_instance("inst-a")] == [row.id]


# ── read API ────────────────────────────────────────────────────────────────


class _RepoDouble:
    def __init__(self, rows: list[Any]) -> None:
        self.rows = rows
        self.calls: list[Any] = []

    def list_recent_hints(self, limit: int = 1000) -> list[Any]:
        self.calls.append(("recent", limit))
        return list(self.rows)[:limit]

    def list_all_hints(self) -> list[Any]:
        self.calls.append(("all", None))
        return list(self.rows)


class _Manager:
    def __init__(self, repo: Any = None, attribute: str = "_bash_spawn_repository") -> None:
        setattr(self, attribute, repo)


class TestLoadRecentHints:
    def test_engine_path_returns_parsed_rows_newest_first(self, engine, repo) -> None:
        for created, tracking in (
            ("2026-12-20T10:00:00+00:00", "1" * 32),
            ("2026-12-20T12:00:00+00:00", "2" * 32),
            ("2026-12-20T11:00:00+00:00", "3" * 32),
        ):
            repo.insert_open_row(
                **_fields(tracking, created_at=created), path_hints=[f"/tmp/{tracking[0]}"], cwd=None
            )
        rows = load_recent_hints(engine)
        assert [r.tracking_id for r in rows] == ["2" * 32, "3" * 32, "1" * 32]
        assert [r.instance_id for r in rows] == ["inst-a"] * 3
        assert [r.cwd for r in rows] == [None, None, None]
        assert [r.path_hints for r in rows] == [["/tmp/2"], ["/tmp/3"], ["/tmp/1"]]
        # every row's hints decode to list[str]
        assert all(parse_hints(r.path_hints) == r.path_hints for r in rows)
        assert all(isinstance(r.path_hints, list) for r in rows)
        assert all(isinstance(p, str) for r in rows for p in r.path_hints)
        assert all(isinstance(r.created_at, str) for r in rows)
        assert rows[0].created_at == "2026-12-20T12:00:00+00:00"
        assert [r.tracking_id for r in load_recent_hints(engine, limit=2)] == ["2" * 32, "3" * 32]

    def test_engine_path_empty(self, engine) -> None:
        assert load_recent_hints(engine) == []

    def test_engine_none_returns_empty(self) -> None:
        assert load_recent_hints(None) == []
        assert load_recent_hints(None, manager=None) == []

    def test_manager_repository_wins(self, engine, repo) -> None:
        repo.insert_open_row(**_fields("e" * 32), path_hints=["/tmp/engine"], cwd=None)
        sentinel_rows = [_RepoDouble([]), "manager-row"]
        double = _RepoDouble(sentinel_rows)
        out = load_recent_hints(engine, manager=_Manager(double), limit=7)
        assert out == sentinel_rows  # the manager's rows, not the engine's
        assert double.calls == [("recent", 7)]

    def test_manager_public_attribute_name(self, engine) -> None:
        double = _RepoDouble(["pub"])
        out = load_recent_hints(engine, manager=_Manager(double, "bash_spawn_repository"))
        assert out == ["pub"]

    def test_manager_list_all_hints_fallback_method(self, engine) -> None:
        class _OnlyAll:
            def list_all_hints(self) -> list[Any]:
                return ["all-row"]

        out = load_recent_hints(engine, manager=_Manager(_OnlyAll()))
        assert out == ["all-row"]

    def test_manager_repo_failure_falls_back_to_engine(self, engine, repo, caplog) -> None:
        repo.insert_open_row(**_fields("f" * 32), path_hints=["/tmp/f"], cwd=None)

        class _RecentRaises:  # only the recent method exists, and it raises
            def list_recent_hints(self, limit: int = 1000) -> list[Any]:
                raise RuntimeError("repo down")

        with caplog.at_level(logging.WARNING, logger=HINTS_LOGGER):
            rows = load_recent_hints(engine, manager=_Manager(_RecentRaises()))
        assert [r.path_hints for r in rows] == [["/tmp/f"]]
        assert any("list_recent_hints failed" in r.getMessage() for r in caplog.records)

    def test_manager_empty_result_falls_through_to_engine(self, engine, repo) -> None:
        """owner_tap precedent: an empty manager read falls through to the
        engine (the manager wiring is a future/test seam, not a fence)."""
        repo.insert_open_row(**_fields("9" * 32), path_hints=["/tmp/nine"], cwd=None)
        rows = load_recent_hints(engine, manager=_Manager(_RepoDouble([])))
        assert [r.path_hints for r in rows] == [["/tmp/nine"]]

    def test_manager_without_repository_uses_engine(self, engine, repo) -> None:
        repo.insert_open_row(**_fields("8" * 32), path_hints=["/tmp/eight"], cwd=None)

        class _Bare:
            other = 1

        rows = load_recent_hints(engine, manager=_Bare())
        assert [r.path_hints for r in rows] == [["/tmp/eight"]]
        assert load_recent_hints(engine, manager=None) != []

    def test_real_repository_as_manager_repo(self, repo) -> None:
        repo.insert_open_row(**_fields("6" * 32), path_hints=["/tmp/six"], cwd="/tmp/wd")
        rows = load_recent_hints(repo.engine, manager=_Manager(repo), limit=5)
        assert len(rows) == 1
        assert rows[0].path_hints == ["/tmp/six"]
        assert rows[0].cwd == "/tmp/wd"

    def test_broken_engine_returns_empty_with_warning(self, caplog) -> None:
        broken = create_engine("sqlite:////nonexistent-dw21/dir/hints.db")
        try:
            with caplog.at_level(logging.WARNING, logger=HINTS_LOGGER):
                assert load_recent_hints(broken) == []
        finally:
            broken.dispose()
        assert any("spawn hints: read failed" in r.getMessage() for r in caplog.records)

    def test_non_engine_object_returns_empty_with_warning(self, caplog) -> None:
        with caplog.at_level(logging.WARNING, logger=HINTS_LOGGER):
            assert load_recent_hints(object()) == []
        assert any("spawn hints: read failed" in r.getMessage() for r in caplog.records)

    def test_bad_limit_never_raises(self, engine) -> None:
        assert load_recent_hints(engine, limit="not-an-int") == []

    def test_module_all_exports(self) -> None:
        mod = importlib.import_module("daemon.repositories.bash_spawn.path_hints")
        assert {"extract_path_hints", "load_recent_hints", "parse_hints"} <= set(mod.__all__)
        assert mod.PATH_HINT_PREFIX == "/tmp/"
        assert mod.PATH_HINT_MAX_TOKENS == 16
        assert mod.PATH_HINT_MAX_CHARS == 256


# ── schema / 3-site lockstep ────────────────────────────────────────────────


class TestSchemaAndLockstep:
    def test_table_and_index_names_in_metadata(self) -> None:
        assert BashSpawnPathHint.__tablename__ == "bash_spawn_path_hints"
        assert "bash_spawn_path_hints" in SQLModel.metadata.tables
        idx = {i.name: i for i in BashSpawnPathHint.__table__.indexes}
        assert UQ_PATH_HINT_TRACKING_ID in idx
        assert IDX_PATH_HINT_CREATED_AT in idx
        assert idx[UQ_PATH_HINT_TRACKING_ID].unique is True
        assert [c.name for c in idx[UQ_PATH_HINT_TRACKING_ID].columns] == ["tracking_id"]
        assert [c.name for c in idx[IDX_PATH_HINT_CREATED_AT].columns] == ["created_at"]

    def test_columns_and_nullability(self) -> None:
        cols = {c.name: c for c in BashSpawnPathHint.__table__.columns}
        assert list(cols) == [
            "id", "tracking_id", "instance_id", "cwd", "path_hints", "created_at",
        ]
        assert cols["id"].primary_key is True
        assert cols["cwd"].nullable is True
        assert cols["path_hints"].nullable is False
        assert cols["created_at"].nullable is False
        assert cols["tracking_id"].nullable is False
        assert cols["instance_id"].nullable is False

    def test_unique_tracking_id_enforced_on_sqlite(self, repo) -> None:
        repo.insert_open_row(**_fields("4" * 32), path_hints=[], cwd="/tmp/wd")
        with pytest.raises(IntegrityError):
            with Session(repo.engine) as session:
                session.add(
                    BashSpawnPathHint(
                        tracking_id="4" * 32, instance_id="inst-z", path_hints=[]
                    )
                )
                session.commit()

    def test_indexes_exist_on_sqlite_table(self, engine) -> None:
        rows = engine.connect().exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND tbl_name='bash_spawn_path_hints'"
        ).fetchall()
        names = {r[0] for r in rows}
        assert UQ_PATH_HINT_TRACKING_ID in names
        assert IDX_PATH_HINT_CREATED_AT in names

    def test_registry_indexes_untouched(self, engine) -> None:
        """The sibling table adds NOTHING to bash_spawn_registry — its own
        index set is exactly the pre-existing four."""
        rows = engine.connect().exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND tbl_name='bash_spawn_registry'"
        ).fetchall()
        names = {r[0] for r in rows}
        assert names == {
            "idx_bash_spawn_registry_instance_open",
            "idx_bash_spawn_registry_boot_open",
            "idx_bash_spawn_registry_pgid",
            "uq_bash_spawn_registry_tracking_id",
        }
        assert "bash_spawn_path_hints" not in {
            t.name for t in BashSpawnRecord.__table__.indexes
        }

    def test_migration_file_present_additive_and_lockstep(self) -> None:
        assert MIGRATION.exists(), MIGRATION
        sql = MIGRATION.read_text(encoding="utf-8")
        assert "APPLY VIA THE MIGRATION RUNNER ONLY" in sql
        assert re.search(r"^-- UP\s*$", sql, re.MULTILINE)
        assert re.search(r"^-- DOWN\s*$", sql, re.MULTILINE)
        assert "CREATE TABLE IF NOT EXISTS bash_spawn_path_hints" in sql
        assert "DROP TABLE IF EXISTS bash_spawn_path_hints" in sql
        # index names byte-identical to the model constants
        assert f"CREATE UNIQUE INDEX IF NOT EXISTS {UQ_PATH_HINT_TRACKING_ID}" in sql
        assert f"CREATE INDEX IF NOT EXISTS {IDX_PATH_HINT_CREATED_AT}" in sql
        assert f"DROP INDEX IF EXISTS {UQ_PATH_HINT_TRACKING_ID};" in sql
        assert f"DROP INDEX IF EXISTS {IDX_PATH_HINT_CREATED_AT};" in sql
        # dual-driver notes
        assert "_ensure_postgres_columns" in sql
        assert "SQLModel.metadata.create_all" in sql
        # additive only: no ALTER of any existing table
        assert "ALTER TABLE" not in sql
        assert "bash_spawn_registry" not in sql.split("CREATE TABLE")[1].split(";")[0]

    def test_migration_prefix_unique_in_corpus(self) -> None:
        versions = MIGRATION.parent
        files = sorted(versions.glob("*.sql"))
        prefixes = [p.stem.split("_")[0] + "_" + p.stem.split("_")[1] for p in files]
        assert len(prefixes) == len(set(prefixes)), "duplicate migration prefix"
        assert prefixes.count("20261220_120000") == 1

    def test_model_registered_via_manager_import_block(self) -> None:
        """The manager's pre-create_all import block registers the model
        (pinned by reading the source: the import tuple names it and the
        metadata assert covers the table)."""
        source = (REPO_ROOT / "daemon" / "manager.py").read_text(encoding="utf-8")
        block = re.search(
            r"from \.repositories\.bash_spawn\.models import \((.*?)\)", source, re.DOTALL
        )
        assert block is not None
        # drop the trailing ``# noqa`` comment before splitting the tuple
        tuple_text = re.sub(r"#[^\n]*", "", block.group(1))
        names = {n.strip() for n in tuple_text.replace("\n", " ").split(",") if n.strip()}
        assert {"BashSpawnRecord", "BashSpawnPathHint"} <= names
        assert '"bash_spawn_path_hints" in SQLModel.metadata.tables' in source


# ── bash seam wiring (the REAL bash tool end-to-end) ────────────────────────

bash_module = importlib.import_module("daemon.tools.bash")
from daemon.tools.bash import BashProcessRegistry  # noqa: E402

INSTANCE = "inst-spawn-hints-tests"


def _file_engine(tmp_path) -> Engine:
    eng = create_engine(
        f"sqlite:///{tmp_path / 'bash-spawn-hints.sqlite'}",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(eng, "connect")
    def _pragma(dbapi_conn, _record):  # noqa: ANN001
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA busy_timeout=10000")
        cur.close()

    return eng


@pytest.fixture
def seam(monkeypatch, tmp_path):
    """Patch the bash tool's process registry with a durable writer over a
    real file-backed SQLite engine (the insert runs on the bounded executor
    thread)."""
    monkeypatch.delenv(ENV_KILL_SWITCH, raising=False)
    registry = BashProcessRegistry()
    monkeypatch.setattr(bash_module, "get_bash_process_registry", lambda: registry)
    eng = _file_engine(tmp_path)
    SQLModel.metadata.create_all(eng)
    repo = BashSpawnRepository(engine=eng)
    registry.set_durable_writer(repo)
    yield repo
    eng.dispose()


class TestBashSeamWiring:
    async def test_tmp_token_lands_one_hint_row_beside_spawn_row(self, seam, caplog) -> None:
        with caplog.at_level(logging.DEBUG, logger="daemon.tools.bash"):
            out = await bash_module.bash.coroutine(
                command="echo FOO=/tmp/env-probe-value /tmp/dw21-hint-probe",
                instance_id=INSTANCE,
            )
        assert "EXIT CODE: 0" in out
        rows = seam.list_open_by_instance(INSTANCE)
        assert len(rows) == 1
        hints = seam.list_recent_hints()
        assert len(hints) == 1
        assert hints[0].tracking_id == rows[0].tracking_id
        assert hints[0].instance_id == INSTANCE
        assert hints[0].created_at == rows[0].created_at
        assert hints[0].path_hints == ["/tmp/dw21-hint-probe"]
        assert hints[0].cwd is None  # workdir unset ⇒ nothing recorded
        # privacy: the env VALUE never lands; the raw command is never logged
        assert "/tmp/env-probe-value" not in str(hints[0].path_hints)
        assert not any(
            "dw21-hint-probe" in r.getMessage() or "env-probe-value" in r.getMessage()
            for r in caplog.records
        )

    async def test_list_form_command_records_hints(self, seam) -> None:
        out = await bash_module.bash.coroutine(
            command=["echo", "/tmp/list-a", "/tmp/list-b"],
            instance_id=INSTANCE,
        )
        assert "EXIT CODE: 0" in out
        hints = seam.list_recent_hints()
        assert [h.path_hints for h in hints] == [["/tmp/list-a", "/tmp/list-b"]]

    async def test_list_form_sh_c_script_records_hint(self, seam) -> None:
        """The requirement-A class: a list-form `sh -c "<script>"` spawn
        must be attributable (the script lives inside ONE argv item)."""
        out = await bash_module.bash.coroutine(
            command=["/bin/sh", "-c", "echo K=/tmp/env-v /tmp/sh-c-probe"],
            instance_id=INSTANCE,
        )
        assert "EXIT CODE: 0" in out
        hints = seam.list_recent_hints()
        assert [h.path_hints for h in hints] == [["/tmp/sh-c-probe"]]

    async def test_no_tmp_command_writes_spawn_row_only(self, seam) -> None:
        out = await bash_module.bash.coroutine(command="echo hi", instance_id=INSTANCE)
        assert "EXIT CODE: 0" in out
        assert len(seam.list_open_by_instance(INSTANCE)) == 1
        assert seam.list_recent_hints() == []

    async def test_tmp_workdir_recorded_as_cwd(self, seam, tmp_path) -> None:
        """A /tmp workdir is the attribution-relevant cwd (recorded); the
        pytest tmp_path is under /tmp on this host — assert conditionally
        so the test stays honest on hosts where it is not."""
        out = await bash_module.bash.coroutine(
            command="echo hi", instance_id=INSTANCE, workdir=str(tmp_path)
        )
        assert "EXIT CODE: 0" in out
        hints = seam.list_recent_hints()
        expected = str(tmp_path) if str(tmp_path).startswith("/tmp/") else None
        if expected is None:
            assert hints == []
        else:
            assert len(hints) == 1
            assert hints[0].cwd == os.path.normpath(str(tmp_path))
            assert hints[0].path_hints == []

    async def test_non_tmp_workdir_not_recorded(self, seam) -> None:
        out = await bash_module.bash.coroutine(
            command="echo hi", instance_id=INSTANCE, workdir="/"
        )
        assert "EXIT CODE: 0" in out
        assert seam.list_recent_hints() == []
