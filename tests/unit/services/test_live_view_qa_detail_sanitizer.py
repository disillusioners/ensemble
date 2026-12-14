"""Unit tests for the P4 server-side excerpt flattener.

``daemon.services.live_view_qa_render._flatten_detail_excerpt``
implements the EXACT algorithm of security-design.md §2.3 (decision
D2: the collapsed excerpt needs NO sanitizer — it is flattened to
bounded plain text server-side and ``html.escape``d by the renderer;
it is never rendered as HTML, so it adds no CSP surface).

The step ORDER is load-bearing (§2.3 note): fence neutralization MUST
precede the line bound — the line-bound join removes newlines and
would otherwise leak raw mermaid/graph source into the excerpt.

Caller contract: the flattener returns UNESCAPED text; the renderer
(``_detail_block``) applies ``html.escape`` before the excerpt enters
the page.
"""

from __future__ import annotations

import re

import pytest

from daemon.services.live_view_qa_render import (
    _DETAIL_EXCERPT_MAX_CHARS,
    _DETAIL_EXCERPT_MAX_LINES,
    _flatten_detail_excerpt,
)


def test_script_stripped():
    """A ``<script>`` body dies BEFORE the tag strip — never as text.

    Note (§2.3 step 4): the tag step removes ALL tags, so ``<p>x</p>``
    arrives as the bare text ``x`` — the survival assertion is on the
    TEXT, not on the markup (the test-plan's literal ``<p>x</p>``
    expectation contradicts the algorithm's own tag-strip step; the
    algorithm is authority).
    """
    out = _flatten_detail_excerpt("<p>x</p><script>alert(1)</script>")
    assert "<script" not in out
    assert "alert" not in out
    assert "x" in out
    assert out.strip() == "x"


def test_onerror_stripped():
    out = _flatten_detail_excerpt('<img src=x onerror="alert(1)">')
    assert "onerror" not in out


def test_javascript_url_blocked():
    out = _flatten_detail_excerpt('<a href="javascript:alert(1)">x</a>')
    assert "javascript:" not in out
    assert "javascript" not in out.lower()


def test_data_html_url_blocked():
    out = _flatten_detail_excerpt('<iframe src="data:text/html,<b>x</b>"></iframe>')
    assert "data:text/html" not in out.lower()


def test_excerpt_bounds():
    """A long paragraph is bounded: max chars + the ellipsis marker.

    The bound is §2.3 step 9 verbatim: ``s[:200].rstrip() + "…"`` —
    a 200-char CONTENT slice plus the ellipsis marker, so the total
    rendered excerpt is at most ``_DETAIL_EXCERPT_MAX_CHARS + 1``
    characters.
    """
    text = "word " * 100  # 500 chars of flattened prose
    out = _flatten_detail_excerpt(text)
    assert len(out) <= _DETAIL_EXCERPT_MAX_CHARS + 1
    assert out.endswith("…")
    assert len(out.rstrip("…").rstrip()) <= _DETAIL_EXCERPT_MAX_CHARS
    # the excerpt is a PREFIX of the flattened text (no fabrication)
    assert text.strip().startswith(out.rstrip("…").rstrip())


def test_excerpt_line_bound():
    """At most ``_DETAIL_EXCERPT_MAX_LINES`` non-empty lines survive."""
    lines = [f"line{i} " + "a" * 30 for i in range(10)]
    out = _flatten_detail_excerpt("\n".join(lines))
    assert "\n" not in out
    # the FOURTH line's content is gone
    assert "line3" not in out
    assert "line0" in out and "line1" in out and "line2" in out


def test_fence_before_line_bound():
    """Fence neutralization precedes the line bound (the §2.3 note).

    A multi-line fence INSIDE a longer detail must not leak its source
    through the line-bound join.
    """
    detail = (
        "intro line\n"
        "```mermaid\ngraph TD\nA-->B\nC-->D\nE-->F\n```\n"
        "after line"
    )
    out = _flatten_detail_excerpt(detail)
    assert "graph TD" not in out
    assert "A-->" not in out
    assert "diagram — expand to view" in out


def test_mermaid_only_non_empty_placeholder():
    out = _flatten_detail_excerpt("```mermaid\ngraph TD\nA-->B\n```")
    assert out
    assert "diagram — expand to view" in out
    assert "graph TD" not in out
    assert "A-->" not in out


def test_plain_fence_placeholder():
    out = _flatten_detail_excerpt("```\nplain code\n```")
    assert out
    assert "code block — expand to view" in out
    assert "plain code" not in out


def test_fence_case_insensitive_mermaid():
    out = _flatten_detail_excerpt("```MERMAID\ngraph TD\nA-->B\n```")
    assert "diagram — expand to view" in out


def test_iframe_only_non_empty_placeholder():
    out = _flatten_detail_excerpt('<iframe src="https://x.example/e"></iframe>')
    assert out
    assert "embedded content — expand to view" in out
    assert "https://x.example" not in out


def test_image_only_placeholder_without_alt():
    out = _flatten_detail_excerpt('<img src="pic.png">')
    assert out
    assert "image — expand to view" in out


def test_image_placeholder_uses_alt_then_title():
    assert "the alt" in _flatten_detail_excerpt('<img src="p" alt="the alt">')
    assert "the title" in _flatten_detail_excerpt('<img src="p" title="the title">')


def test_image_only_non_empty_alt():
    out = _flatten_detail_excerpt("![alt text](x.png)")
    assert out
    assert "alt text" in out


def test_html_only_flattened():
    out = _flatten_detail_excerpt("<h1>Title</h1><p>body</p>")
    assert out == "Title body"


def test_markdown_flatten_links_and_markers():
    """Line-start markers, emphasis, backticks and links flatten away."""
    detail = (
        "# Head\n\nSome **bold** and *italic* and `code`.\n\n"
        "> quoted\n- one\n[link text](http://x)"
    )
    out = _flatten_detail_excerpt(detail)
    assert "#" not in out
    assert "**" not in out and "*" not in out
    assert "`" not in out
    assert ">" not in out
    assert "http://x" not in out
    assert "Head Some bold and italic and code." in out


def test_markdown_link_flattens_to_text():
    out = _flatten_detail_excerpt("[link text](http://x)")
    assert out == "link text"


def test_no_tag_opener():
    """No excerpt contains an HTML tag opener (``<`` + letter)."""
    inputs = [
        "<div><p>x</p></div>",
        "![a](b)",
        "[t](u)",
        "```js\nif (a < b) { keep(); }\n```",
        "<img src=x onerror=alert(1)>",
        "a < b and c > d",
    ]
    for detail in inputs:
        out = _flatten_detail_excerpt(detail)
        if out is None:
            continue
        assert not re.search(r"<[a-zA-Z]", out), (detail, out)


def test_empty_and_whitespace_detail_are_none():
    for detail in (None, "", "   ", "\n\t  "):
        assert _flatten_detail_excerpt(detail) is None


def test_flattened_to_nothing_is_none():
    """A detail whose flattening yields nothing is NO excerpt (§2.3 step 10)."""
    assert _flatten_detail_excerpt("<script>alert(1)</script>") is None
    assert _flatten_detail_excerpt("<style>p{}</style>") is None


def test_bounds_constants_pinned():
    assert _DETAIL_EXCERPT_MAX_CHARS == 200
    assert _DETAIL_EXCERPT_MAX_LINES == 3


@pytest.mark.parametrize(
    "detail",
    [
        "```mermaid\ngraph TD\nA-->B\n```",
        "<iframe src='https://x'></iframe>",
        "<script>alert(1)</script>",
        "# heading\n- list",
    ],
)
def test_excerpt_is_single_line_and_bounded(detail):
    out = _flatten_detail_excerpt(detail)
    # The script payload NEVER survives into an excerpt: either there
    # is NO excerpt at all (the strongest form), or the excerpt
    # carries neither the tag nor the payload. Asserting only "not
    # None" here would make the ``<script>`` case VACUOUS — it is
    # exactly the case that MUST assert something.
    if "<script" in detail:
        assert out is None or (
            "<script" not in out and "alert(1)" not in out
        )
    if out is None:
        return
    assert "\n" not in out
    assert len(out) <= _DETAIL_EXCERPT_MAX_CHARS + 1
