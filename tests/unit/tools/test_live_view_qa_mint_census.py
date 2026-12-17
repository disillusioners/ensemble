"""D3b precondition leg (y) — the passcode-mint caller CENSUS (HARD GATE).

The ruled invariant behind ``script-src 'self'`` in the SPA shell
(plan §11 R-SEED-ROOTS, decisions.md D3b (iv) threat sentence) is
GATE-BASED, not extension-based: script MIME is reachable on the
ANONYMOUS public lane only for ``reports`` (whose rows exist) and for
the read-only, extension-gated, ``read_only``-fenced ``qa-app`` asset
root. The gate that keeps every other root closed is gate #3 — the
passcode-row existence check. The census below enumerates every
``passcode_service.mint`` / ``.refresh`` caller so a NEW one cannot
land unnoticed; it is a drift alarm over the CORRECTED invariant
(rows minted elsewhere are passcode-gated, never anonymous), not a
claim that ``reports`` is the only minting root.

CENSUS (measured, 2026-12-16, branch ``feature/qna-angular-spa``):

| file                          | call      | root argument     | what it serves                  |
|-------------------------------|-----------|-------------------|---------------------------------|
| ``tools/view_write.py``       | refresh   | ``REPORTS_ROOT_NAME`` | generic agent HTML page     |
| ``tools/view_write.py``       | mint      | ``REPORTS_ROOT_NAME`` | generic agent HTML page     |
| ``tools/view_write.py``       | mint      | ``REPORTS_ROOT_NAME`` | generic agent HTML page     |
| ``tools/live_view_qa.py``     | mint      | ``REPORTS_ROOT_NAME`` | interactive Q&A page        |
| ``tools/board_link.py``       | refresh   | ``BOARD_ROOT_NAME``   | the RESERVED board pseudo-root |
| ``tools/board_link.py``       | mint      | ``BOARD_ROOT_NAME``   | the RESERVED board pseudo-root |
| ``tools/board_link.py``       | mint      | ``BOARD_ROOT_NAME``   | the RESERVED board pseudo-root |
| ``tools/live_views.py``       | refresh   | ``root_name`` (ARG)   | ``view_link`` — the agent-facing minter |
| ``tools/live_views.py``       | mint      | ``root_name`` (ARG)   | ``view_link`` — the agent-facing minter |

THE CORRECTED INVARIANT (leader ruling 2026-12-16, Option A):
**no tool mints a passcode row that grants ANONYMOUS access outside
``reports``; ``view_link`` mints passcode-gated rows for any registered
non-reserved root (by-design public sharing), and the anonymous lane
for non-``reports`` paths is a uniform 404 (leg (x)); ``board_link``'s
reserved ``board`` pseudo-root mint is likewise by-design (own gate,
never a file lane).**

How each census site sits against it:

* ``view_write`` / ``view_qa`` (``reports``) — the only roots whose
  rows open the ANONYMOUS file lane.
* ``board`` — a RESERVED name (the router reserves ``public`` AND
  ``board``), served by its own dedicated gate + renderer
  (``_board_gate``), never by the generic file lane: a board row can
  never make a file anonymously fetchable.
* ``view_link`` — the deliberate agent-facing PUBLIC-SHARING minter
  (ari / leader / designer) for any REGISTERED non-reserved root,
  including the agent-writable seed roots ``planning`` /
  ``designer-artifact``. Such a mint is PASSCODE-GATED (verify +
  grant cookie), NOT anonymous; leg (x)
  (``test_live_views_public_lane.py::TestLegXSeedRootsNotAnonymous``)
  proves the anonymous lane is a uniform 404. Restricting it would be
  a PRODUCT decision (Option B) the leader may still take.

This test PINS the census: any NEW mint/refresh caller — or a change
to an existing site's root argument — fails here and must be
adjudicated against the corrected invariant. The census set is a
DRIFT ALARM, not a claim that only ``reports`` mints exist.
"""

from __future__ import annotations

import ast
import pathlib

_DAEMON_ROOT = pathlib.Path(__file__).resolve().parents[3] / "daemon"

_ATTRS = frozenset({"mint", "refresh"})

#: (file, attribute, root argument source) — the measured census,
#: DUPLICATES PRESERVED (F2, round-2 review of 2eff01759): ``view_write``
#: and ``board_link`` each mint TWICE with the same arguments, and a SET
#: literal collapses those pairs — the census must stay LITERAL (9
#: sites, exactly as the docstring's table prints). The set-difference
#: probes run over ``set(_EXPECTED_CENSUS)``; the per-file Counter pin
#: runs over the full list.
_EXPECTED_CENSUS: tuple[tuple[str, str, str | None], ...] = (
    ("daemon/tools/view_write.py", "refresh", "REPORTS_ROOT_NAME"),
    ("daemon/tools/view_write.py", "mint", "REPORTS_ROOT_NAME"),
    ("daemon/tools/view_write.py", "mint", "REPORTS_ROOT_NAME"),
    ("daemon/tools/live_view_qa.py", "mint", "REPORTS_ROOT_NAME"),
    ("daemon/tools/board_link.py", "refresh", "BOARD_ROOT_NAME"),
    ("daemon/tools/board_link.py", "mint", "BOARD_ROOT_NAME"),
    ("daemon/tools/board_link.py", "mint", "BOARD_ROOT_NAME"),
    ("daemon/tools/live_views.py", "refresh", "root_name"),
    ("daemon/tools/live_views.py", "mint", "root_name"),
)


def _census() -> list[tuple[str, str, str | None]]:
    """Walk ``daemon/`` and collect every passcode mint/refresh call site.

    The result is a DUPLICATES-PRESERVING LIST (F2, round-2 review of
    2eff01759): a file can mint twice with the same arguments
    (``view_write``'s two ``mint`` sites, ``board_link``'s two), and a
    SET collapses them — the census must stay LITERAL (9 sites, not
    7 distinct tuples). The material invariant (a NEW site or a changed
    root argument trips) is unaffected: the set-difference probes run
    over the same tuples.

    Two call shapes exist and both are covered:

    * DIRECT — ``passcode_service.mint(root, rel, actor)`` (a Call whose
      func is the attribute);
    * DEFERRED — ``asyncio.to_thread(passcode_service.mint, root, rel,
      actor)`` (the attribute is a bare ARGUMENT of the ``to_thread``
      call, the root is the ARGUMENT AFTER it).
    """
    found: list[tuple[str, str, str | None]] = []
    for py in sorted(_DAEMON_ROOT.rglob("*.py")):
        text = py.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(text)
        except SyntaxError:  # pragma: no cover — daemon parses today
            continue
        rel = py.relative_to(_DAEMON_ROOT.parent).as_posix()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            # DIRECT shape.
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr in _ATTRS
                and "passcode"
                in (ast.get_source_segment(text, func.value) or "")
            ):
                root = (
                    ast.get_source_segment(text, node.args[0])
                    if node.args
                    else None
                )
                found.append((rel, func.attr, root))
                continue
            # DEFERRED shape: the attribute rides an argument position.
            for index, arg in enumerate(node.args):
                if (
                    isinstance(arg, ast.Attribute)
                    and arg.attr in _ATTRS
                    and "passcode"
                    in (ast.get_source_segment(text, arg.value) or "")
                ):
                    root = (
                        ast.get_source_segment(text, node.args[index + 1])
                        if index + 1 < len(node.args)
                        else None
                    )
                    found.append((rel, arg.attr, root))
    return found


class TestPasscodeMintCensus:
    """(y) — every passcode mint/refresh caller is enumerated."""

    def test_census_matches_the_measured_set(self):
        """The material invariant — a NEW site or a changed root trips.

        Set arithmetic over the census tuples: the DUPLICATES in the
        list do not matter here (the per-file Counter pin below owns
        the literal counts).
        """
        actual = _census()
        actual_set = set(actual)
        expected_set = set(_EXPECTED_CENSUS)
        new_sites = actual_set - expected_set
        vanished = expected_set - actual_set
        assert not new_sites, (
            "NEW passcode mint/refresh call site(s) — adjudicate against "
            f"the D3b invariant before landing: {sorted(new_sites)}"
        )
        assert not vanished, (
            "expected mint/refresh call site(s) vanished — update the "
            f"census deliberately: {sorted(vanished)}"
        )

    def test_census_is_literal_per_file_and_attribute(self):
        """F2 — the bookkeeping is LITERAL, not set-collapsed.

        A ``Counter`` over ``(file, attribute)`` pairs pins the
        duplicate same-arg sites exactly: ``view_write`` refreshes once
        and mints TWICE, ``board_link`` likewise, ``live_view_qa`` once,
        ``live_views`` (``view_link``) refresh + mint — 9 sites in 4
        files, as the module docstring's census table prints. A site
        added OR removed — even a duplicate of an existing tuple —
        trips here.
        """
        from collections import Counter

        actual_counts = Counter(
            (file_name, attr) for file_name, attr, _root in _census()
        )
        expected_counts = Counter(
            (file_name, attr) for file_name, attr, _root in _EXPECTED_CENSUS
        )
        assert actual_counts == expected_counts, (
            "the mint/refresh census drifted (the docstring's 9-site "
            "table is LITERAL): "
            f"actual={dict(actual_counts)} expected={dict(expected_counts)}"
        )
        # The literal total, stated once so the number is greppable.
        assert sum(actual_counts.values()) == 9

    def test_every_site_is_confined_to_the_four_documented_tools(self):
        files = {site[0] for site in _census()}
        assert files == {
            "daemon/tools/view_write.py",
            "daemon/tools/live_view_qa.py",
            "daemon/tools/board_link.py",
            "daemon/tools/live_views.py",
        }

    def test_root_constants_are_the_ruled_values(self):
        from daemon.services.live_views import is_reserved_root_name
        from daemon.tools.board_link import BOARD_ROOT_NAME
        from daemon.tools.live_view_qa import REPORTS_ROOT_NAME

        assert REPORTS_ROOT_NAME == "reports"
        assert BOARD_ROOT_NAME == "board"
        # The board row can never open the generic file lane: ``board``
        # is a RESERVED name (the router 404s it on the catch-all).
        assert is_reserved_root_name("board") is True

    def test_the_reports_only_minters_are_the_file_owning_tools(self):
        """view_write / view_qa mint ONLY after writing into reports."""
        from daemon.tools.live_view_qa import REPORTS_ROOT_NAME as qa_root
        from daemon.tools.view_write import REPORTS_ROOT_NAME as write_root

        assert qa_root == write_root == "reports"

    def test_view_link_is_the_documented_arbitrary_root_exception(self):
        """``view_link`` mints for any REGISTERED non-reserved root.

        Its row is PASSCODE-GATED, so it never widens the ANONYMOUS
        surface (leg (x) pins the uniform 404). Pinned here so the
        exception is visible, not accidental.
        """
        source = (
            _DAEMON_ROOT / "tools" / "live_views.py"
        ).read_text(encoding="utf-8")
        assert "is_reserved_root_name(root_name)" in source
        assert "service.has_root(root_name)" in source
        # The tool refuses reserved names before minting (three-layer
        # guard mirror) — so a row can never be keyed on ``public`` /
        # ``board`` through this path.
        assert "Error: root_name {root_name!r} is reserved" in source
