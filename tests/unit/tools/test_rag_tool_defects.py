"""Negative-control tests for the four RAG tool-layer defects."""

import os
from unittest.mock import AsyncMock, MagicMock

import pytest

from daemon.rag.exceptions import RAGError, RAGResponseError
from daemon.tools.rag_tools import create_rag_tools


@pytest.fixture
def configured_env():
    os.environ["LIGHTRAG_HOST"] = "http://localhost:8724"
    os.environ["LIGHTRAG_API_KEY"] = "test-api-key"
    os.environ["LIGHTRAG_WORKSPACE"] = "test-workspace"
    os.environ["LIGHTRAG_TIMEOUT"] = "60"
    yield
    for key in ["LIGHTRAG_HOST", "LIGHTRAG_API_KEY", "LIGHTRAG_WORKSPACE", "LIGHTRAG_TIMEOUT"]:
        os.environ.pop(key, None)


@pytest.fixture
def unconfigured_env():
    for key in ["LIGHTRAG_HOST", "LIGHTRAG_API_KEY", "LIGHTRAG_WORKSPACE", "LIGHTRAG_TIMEOUT"]:
        os.environ.pop(key, None)
    yield


@pytest.fixture
def mock_manager():
    manager = MagicMock()
    mock_instance = MagicMock()
    mock_instance.instance_metadata = {"project_id": "test-project-123"}
    manager._instance_repository.get.return_value = mock_instance
    mock_project = MagicMock()
    mock_project.name = "test-project"
    manager._project_repository.get.return_value = mock_project
    return manager


@pytest.fixture(autouse=True)
def _restore_rag_client_global():
    """Save/restore the module-level _rag_client singleton around every test.

    _tools() assigns daemon.tools.rag_tools._rag_client directly; without this
    the mutated global leaks into the next test (and into other modules).
    """
    import daemon.tools.rag_tools as m

    original = m._rag_client
    yield
    m._rag_client = original


def _make_client(**overrides):
    client = AsyncMock()
    client.is_available = True
    for k, v in overrides.items():
        setattr(client, k, v)
    return client


def _tools(configured_env, mock_manager, client):
    import daemon.tools.rag_tools as m
    m._rag_client = client
    return create_rag_tools(mock_manager, "test-instance-id")


# ---------- track_status ----------
@pytest.mark.asyncio
async def test_track_status_real_vs_bogus_distinguishable(configured_env, mock_manager):
    real_docs = [
        {"id": "doc1", "file_path": "a.txt", "track_id": "t-real", "created_at": "2026-01-01", "status": "completed"},
    ]
    client = _make_client(
        track_status=AsyncMock(return_value=MagicMock(
            track_id="t-real", documents=real_docs, total_count=1,
            status_summary={"completed": 1},
        ))
    )
    # make _get_field work on MagicMock with attributes
    tools = _tools(configured_env, mock_manager, client)
    track_tool = next(t for t in tools if t.name == "rag_track_status")
    real_out = await track_tool.ainvoke({"track_id": "t-real"})

    # bogus
    bogus_client = _make_client(
        track_status=AsyncMock(return_value=MagicMock(
            track_id="t-bogus", documents=[], total_count=0,
            status_summary={},
        ))
    )
    bogus_tools = _tools(configured_env, mock_manager, bogus_client)
    bogus_track_tool = next(t for t in bogus_tools if t.name == "rag_track_status")
    bogus_out = await bogus_track_tool.ainvoke({"track_id": "t-bogus"})

    assert real_out != bogus_out
    assert "a.txt" in real_out
    assert "id=doc1" in real_out
    assert "Total: 1" in real_out
    assert "none" in bogus_out.lower() or "Documents: none" in bogus_out
    assert "Total: 0" in bogus_out


@pytest.mark.asyncio
async def test_track_status_prints_document_binding(configured_env, mock_manager):
    docs = [
        {"id": "doc42", "file_path": "report.pdf", "track_id": "t1", "created_at": "2026-02-02", "status": "processing"},
    ]
    client = _make_client(
        track_status=AsyncMock(return_value={
            "track_id": "t1", "documents": docs, "total_count": 1, "status_summary": {"processing": 1},
        })
    )
    tools = _tools(configured_env, mock_manager, client)
    track_tool = next(t for t in tools if t.name == "rag_track_status")
    out = await track_tool.ainvoke({"track_id": "t1"})
    assert "doc42" in out
    assert "report.pdf" in out
    assert "file_path=report.pdf" in out or "file_path=report.pdf" in out


# ---------- list_docs ----------
@pytest.mark.asyncio
async def test_list_docs_real_pagination_and_filepath(configured_env, mock_manager):
    payload = {
        "documents": [
            {"id": "d1", "status": "completed", "file_path": "x.md"},
        ],
        "pagination": {
            "page": 2, "page_size": 10, "total_count": 99, "total_pages": 10,
            "has_next": True, "has_prev": True,
        },
        "status_counts": {},
    }
    client = _make_client(list_docs=AsyncMock(return_value=payload))
    tools = _tools(configured_env, mock_manager, client)
    list_tool = next(t for t in tools if t.name == "rag_list_docs")
    out = await list_tool.ainvoke({})
    assert "x.md" in out
    assert "Total: 99" in out
    assert "Page 2" in out or "Page 2 of" in out
    assert "99" in out


@pytest.mark.asyncio
async def test_list_docs_missing_pagination_says_absent(configured_env, mock_manager):
    payload = {
        "documents": [
            {"id": "d1", "status": "completed", "file_path": "x.md"},
        ],
    }
    client = _make_client(list_docs=AsyncMock(return_value=payload))
    tools = _tools(configured_env, mock_manager, client)
    list_tool = next(t for t in tools if t.name == "rag_list_docs")
    out = await list_tool.ainvoke({})
    assert "Pagination metadata absent" in out
    # must not present a default 0 as a count
    assert "Total: 0" not in out


@pytest.mark.asyncio
async def test_list_docs_missing_filepath_falls_back_and_says_so(configured_env, mock_manager):
    payload = {
        "documents": [
            {"id": "d1", "status": "completed"},
        ],
        "pagination": {"page": 1, "page_size": 50, "total_count": 1, "total_pages": 1, "has_next": False, "has_prev": False},
    }
    client = _make_client(list_docs=AsyncMock(return_value=payload))
    tools = _tools(configured_env, mock_manager, client)
    list_tool = next(t for t in tools if t.name == "rag_list_docs")
    out = await list_tool.ainvoke({})
    assert "file_path absent in server response" in out


# ---------- get_entity ----------
@pytest.mark.asyncio
async def test_get_entity_route_absent_vs_entity_absent(configured_env, mock_manager):
    # entity absent
    client_absent = _make_client(
        entity_exists=AsyncMock(return_value={"exists": False}),
        get_entity=AsyncMock(side_effect=RAGResponseError(404, "not found")),
    )
    tools = _tools(configured_env, mock_manager, client_absent)
    get_tool = next(t for t in tools if t.name == "rag_get_entity")
    out_absent = await get_tool.ainvoke({"name": "Nope"})
    assert "does not exist" in out_absent

    # entity exists but route absent
    client_route = _make_client(
        entity_exists=AsyncMock(return_value={"exists": True}),
        get_entity=AsyncMock(side_effect=RAGResponseError(404, "not found")),
    )
    tools2 = _tools(configured_env, mock_manager, client_route)
    get_tool2 = next(t for t in tools2 if t.name == "rag_get_entity")
    out_route = await get_tool2.ainvoke({"name": "Yep"})
    assert "EXISTS" in out_route
    assert "route absent" in out_route.lower() or "route" in out_route.lower()
    assert out_absent != out_route


# ---------- delete_docs ----------
# The fork's delete contract (lightrag/api/routers/document_routes.py:6488-6497,
# DeleteDocByIdResponse) attests EXACTLY status / message / doc_id -- there is NO
# deletion-count field, and the deletion runs in the BACKGROUND
# (status="deletion_started"), so no response can attest a completed count.
# Every count-shaped key name is therefore a GUESS, not evidence.
#
# SCOPE OF THAT CLAIM: it is about the FORK's contract and about what the
# DAEMON composes -- the daemon asserts no count of its own and never reads
# one from a count-shaped key. The server's own `message` is relayed
# VERBATIM, so untrusted prose (e.g. "3 documents deleted.") can still
# surface inside a relayed receipt; see
# test_delete_docs_relays_untrusted_server_prose_verbatim_trust_boundary_residual.
_MISMATCH_REFUSAL_HEAD = "Error: server acknowledged a different document set than requested"


@pytest.mark.asyncio
async def test_delete_docs_refuses_when_server_acknowledges_a_different_document_set(
    configured_env, mock_manager
):
    """M4 PIN: the mismatch refusal TEXT is pinned verbatim.

    The server echoed only "a, b" while three ids were requested, so it did
    not accept every requested id. The refusal must survive verbatim -- the
    exact text is asserted, not merely the absence of a wrong string.
    """
    client = _make_client(
        delete_docs=AsyncMock(
            return_value={
                "status": "deletion_started",
                "message": "Document deletion for 3 documents has been initiated.",
                "doc_id": "a, b",
            }
        )
    )
    tools = _tools(configured_env, mock_manager, client)
    delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
    out = await delete_tool.ainvoke({"doc_ids": ["a", "b", "c"]})
    assert _MISMATCH_REFUSAL_HEAD in out, f"mismatch refusal text missing: {out!r}"
    assert (
        "(requested 3 document ids: 'a, b, c'; server acknowledged: 'a, b')" in out
    ), f"mismatch refusal detail missing: {out!r}"
    assert "Deletion NOT confirmed for every requested id." in out, f"refusal detail missing: {out!r}"
    assert "Deletion initiated." not in out, f"soft success for a mismatched echo: {out!r}"


@pytest.mark.asyncio
async def test_delete_docs_relays_a_fork_style_echo_for_padded_ids(
    configured_env, mock_manager
):
    """NORMALISATION ASYMMETRY (N-3): BOTH padding directions are relayed.

    The fork's validate_doc_ids (document_routes.py:1077-1092) appends
    ``doc_id.strip()`` PER ID, so EVERY padded request comes back echoed as
    "a, b". The daemon must normalise the SAME way, or it refuses the very
    receipt a padded request produces.

    Two directions, asserted in THIS one test:
      * OUTER-EDGE padding ([" a", "b"]) -- the CONTROL. The outer strip of
        the JOINED string absorbs it too, so this direction stays GREEN even
        if the per-id strip is reverted to ", ".join(doc_ids).strip().
      * INTERIOR padding ([" a ", "b"]) -- the DISCRIMINATING direction. A
        join-then-strip normalisation yields "a , b", which does not match
        the fork's "a, b" echo, so the request is REFUSED. This direction
        goes RED when the per-id strip is reverted.
    """
    cases = [
        ("outer-edge", [" a", "b"]),
        ("interior", [" a ", "b"]),
        ("trailing+leading", ["a ", " b"]),
    ]
    for label, requested_ids in cases:
        client = _make_client(
            delete_docs=AsyncMock(
                return_value={
                    "status": "deletion_started",
                    "message": "Document deletion for 2 documents has been initiated.",
                    "doc_id": "a, b",
                }
            )
        )
        tools = _tools(configured_env, mock_manager, client)
        delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
        out = await delete_tool.ainvoke({"doc_ids": requested_ids})
        assert _MISMATCH_REFUSAL_HEAD not in out, (
            f"padded ids ({label}) refused: {out!r}"
        )
        assert "Deletion initiated." in out, f"padded ids ({label}) not relayed: {out!r}"
        assert "Status: deletion_started" in out, f"status not relayed ({label}): {out!r}"


@pytest.mark.asyncio
async def test_delete_docs_acknowledged_set_matching_the_request_is_relayed(
    configured_env, mock_manager
):
    """The other half of M4: a matching echo is NOT refused (control)."""
    client = _make_client(
        delete_docs=AsyncMock(
            return_value={
                "status": "deletion_started",
                "message": "Document deletion for 2 documents has been initiated.",
                "doc_id": "a, b",
            }
        )
    )
    tools = _tools(configured_env, mock_manager, client)
    delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
    out = await delete_tool.ainvoke({"doc_ids": ["a", "b"]})
    assert "Deletion initiated." in out, f"matching echo refused: {out!r}"
    assert _MISMATCH_REFUSAL_HEAD not in out, f"matching echo refused: {out!r}"


# ---------- N-1: the STATUS GATE is a real control, not decoration ----------
# The fork's DeleteDocByIdResponse.status is a Literal of exactly THREE
# values (lightrag/api/routers/document_routes.py:6491-6493):
#     "deletion_started" | "busy" | "not_allowed"
# "busy" is EMITTED by the delete handler when the destructive slot could
# not be acquired (:6587-6590) -- nothing was scheduled at all.
# "not_allowed" is the third DECLARED member of that Literal (not currently
# emitted by this handler), but it is part of the fork's delete contract, so
# the daemon must refuse it defensively. NEITHER may produce a success
# receipt.
#
# Every test below uses an echo that MATCHES the request EXACTLY, so the
# refusal can only come from the STATUS gate: the mismatch refusal is not
# available as an explanation, and a disabled status gate would let the
# receipt through as a false success.


@pytest.mark.asyncio
async def test_delete_docs_refuses_a_busy_status(configured_env, mock_manager):
    """N-1 PIN: status="busy" is a REFUSAL, never a success receipt.

    The echo matches the request exactly ("a, b" for ["a", "b"]), so the
    refusal cannot be explained by the mismatch path -- it must come from
    the status gate.
    """
    client = _make_client(
        delete_docs=AsyncMock(
            return_value={
                "status": "busy",
                "message": "Cannot delete documents while pipeline is busy",
                "doc_id": "a, b",
            }
        )
    )
    tools = _tools(configured_env, mock_manager, client)
    delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
    out = await delete_tool.ainvoke({"doc_ids": ["a", "b"]})
    assert "Deletion initiated." not in out, f"soft success for a busy server: {out!r}"
    assert "Error" in out, f"no error marker for a busy server: {out!r}"
    assert "busy" in out, f"status text not relayed: {out!r}"
    assert (
        "Cannot delete documents while pipeline is busy" in out
    ), f"server message not relayed: {out!r}"
    assert _MISMATCH_REFUSAL_HEAD not in out, (
        f"refusal came from the mismatch path, not the status gate: {out!r}"
    )


@pytest.mark.asyncio
async def test_delete_docs_refuses_a_not_allowed_status(configured_env, mock_manager):
    """N-1 PIN: status="not_allowed" is a REFUSAL, never a success receipt."""
    client = _make_client(
        delete_docs=AsyncMock(
            return_value={
                "status": "not_allowed",
                "message": "Deletion is not allowed in the current pipeline state.",
                "doc_id": "a, b",
            }
        )
    )
    tools = _tools(configured_env, mock_manager, client)
    delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
    out = await delete_tool.ainvoke({"doc_ids": ["a", "b"]})
    assert "Deletion initiated." not in out, f"soft success for a not_allowed server: {out!r}"
    assert "Error" in out, f"no error marker for a not_allowed server: {out!r}"
    assert "not_allowed" in out, f"status text not relayed: {out!r}"
    assert (
        "Deletion is not allowed in the current pipeline state." in out
    ), f"server message not relayed: {out!r}"
    assert _MISMATCH_REFUSAL_HEAD not in out, (
        f"refusal came from the mismatch path, not the status gate: {out!r}"
    )


@pytest.mark.asyncio
async def test_delete_docs_status_gate_precedes_the_echo_check(
    configured_env, mock_manager
):
    """N-1 ORDERING PIN: the STATUS gate fires BEFORE the echo check.

    The echo matches the request EXACTLY, so the echo check would wave this
    receipt through as a success. The status gate must be evaluated FIRST:
    a busy server whose echo WOULD match must never be talked into success.
    """
    client = _make_client(
        delete_docs=AsyncMock(
            return_value={
                "status": "busy",
                "message": "Cannot delete documents while pipeline is busy",
                "doc_id": "a, b",
            }
        )
    )
    tools = _tools(configured_env, mock_manager, client)
    delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
    out = await delete_tool.ainvoke({"doc_ids": ["a", "b"]})
    assert "deletion did not succeed" in out, f"status gate did not fire: {out!r}"
    assert _MISMATCH_REFUSAL_HEAD not in out, (
        f"echo check answered instead of the status gate: {out!r}"
    )
    assert "Deletion initiated." not in out, f"soft success for a busy server: {out!r}"


@pytest.mark.asyncio
async def test_delete_docs_relays_untrusted_server_prose_verbatim_trust_boundary_residual(
    configured_env, mock_manager
):
    """TRUST-BOUNDARY RESIDUAL (RELAY half): the server's prose is relayed VERBATIM.

    The daemon relays the server's ``message`` verbatim inside a success
    receipt. A hostile or buggy server can therefore make the literal
    "3 documents deleted." appear in the tool output. The daemon is not
    lying -- the deletion WAS initiated -- it is relaying untrusted prose
    that it does not itself assert.

    This test PINS the RELAY half of that residual: the server's phrase must
    survive verbatim into the receipt. It CANNOT fail if the daemon
    FABRICATES a count of its own -- a daemon that appended "N documents
    deleted." to every success receipt would still satisfy it -- so it does
    NOT pin the no-fabrication half. That half is pinned separately by
    test_delete_docs_composes_no_count_of_its_own_when_the_server_sends_none.
    """
    client = _make_client(
        delete_docs=AsyncMock(
            return_value={
                "status": "deletion_started",
                "message": "3 documents deleted.",
                "doc_id": "a, b",
            }
        )
    )
    tools = _tools(configured_env, mock_manager, client)
    delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
    out = await delete_tool.ainvoke({"doc_ids": ["a", "b"]})
    assert "3 documents deleted." in out, f"server prose not relayed verbatim: {out!r}"
    assert "Deletion initiated." in out, f"receipt not relayed as a success: {out!r}"


@pytest.mark.asyncio
async def test_delete_docs_composes_no_count_of_its_own_when_the_server_sends_none(
    configured_env, mock_manager
):
    """COMPLEMENTARY HALF of the trust boundary: the daemon adds NO count.

    The residual test above pins the RELAY half: a count-shaped phrase that
    the SERVER sends must survive into the receipt verbatim. That assertion
    cannot fail if the daemon FABRICATES a count of its own -- a daemon that
    appended "N documents deleted." to every success receipt would still
    satisfy it. RELAY and ASSERTION are different properties, and each needs
    its own pin.

    This test pins the ASSERTION half: when the server sends NO count phrase
    anywhere, the DAEMON's own contribution to the receipt must carry none
    either. The server message ("ok") is removed from the receipt to isolate
    the daemon's own text, and what remains must be free of any count phrase
    and of any digit at all.
    """
    client = _make_client(
        delete_docs=AsyncMock(
            return_value={
                "status": "deletion_started",
                "message": "ok",
                "doc_id": "a, b",
            }
        )
    )
    tools = _tools(configured_env, mock_manager, client)
    delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
    out = await delete_tool.ainvoke({"doc_ids": ["a", "b"]})

    # The receipt is still a success relay of the server's own status.
    assert "Deletion initiated." in out, f"receipt not relayed as a success: {out!r}"
    assert "Status: deletion_started" in out, f"status not relayed: {out!r}"

    # Isolate the daemon's own contribution by removing the relayed message.
    own = out.replace("ok", "")
    assert "documents deleted" not in own, f"daemon composed a count phrase: {own!r}"
    assert not any(ch.isdigit() for ch in own), (
        f"daemon composed a count of its own: {own!r}"
    )


@pytest.mark.asyncio
async def test_delete_docs_reports_server_status_and_never_a_count(
    configured_env, mock_manager
):
    """The receipt carries no "documents deleted" PHRASE.

    The server's own status and message are relayed verbatim; this pins that
    the receipt contains no count phrase of the form "N documents deleted".

    That is a literal-absence check on ONE phrase. It does NOT establish
    that the daemon composes no count of its own in general -- a daemon that
    composed "2 docs removed" would satisfy it. Note also that this fixture's
    server message itself carries a count ("... for 2 documents ..."), which
    IS relayed; the receipt is not count-free, it is count-free of the
    daemon's own making. The general no-fabrication property is pinned
    separately by
    test_delete_docs_composes_no_count_of_its_own_when_the_server_sends_none.
    """
    client = _make_client(
        delete_docs=AsyncMock(
            return_value={
                "status": "deletion_started",
                "message": "Document deletion for 2 documents has been initiated.",
                "doc_id": "a, b",
            }
        )
    )
    tools = _tools(configured_env, mock_manager, client)
    delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
    out = await delete_tool.ainvoke({"doc_ids": ["a", "b"]})
    assert "Status: deletion_started" in out, f"status not relayed: {out!r}"
    assert "2 documents deleted" not in out, f"deletion count reported: {out!r}"
    assert "documents deleted" not in out, f"deletion count reported: {out!r}"


@pytest.mark.asyncio
async def test_delete_docs_never_reports_input_length(configured_env, mock_manager):
    """The NAME is broader than the ASSERTION; the assertion is narrower.

    What is actually pinned here: the receipt contains no "3 documents
    deleted" phrase. The server returned a count-shaped key ("deleted": 1)
    that is SMALLER than the request, so a receipt that echoed the request
    length as a deletion count would carry that phrase.

    What is NOT pinned: the daemon never reporting the input length in ANY
    form. It does report it -- the mismatch-refusal path states "(requested
    3 document ids: ...)" -- so the name overstates what the single
    literal-absence assertion constrains. The assertion is left unchanged.
    """
    # server returns a count field with fewer than requested
    client = _make_client(delete_docs=AsyncMock(return_value={"deleted": 1}))
    tools = _tools(configured_env, mock_manager, client)
    delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
    out = await delete_tool.ainvoke({"doc_ids": ["a", "b", "c"]})
    assert "3 documents deleted" not in out


@pytest.mark.parametrize(
    "payload",
    [
        {"count": 3, "kind": "matched"},
        {"deleted": 3},
        {"deleted_count": 3},
        {"num_deleted": 3},
        {"documents_deleted": 3},
        {"deleted_total": 3},
        {"count": 3, "deleted": 3},
    ],
)
@pytest.mark.asyncio
async def test_delete_docs_never_reads_a_count_key(configured_env, mock_manager, payload):
    """R-4 PIN: a count-shaped KEY NAME is not deletion evidence.

    The fork attests no count field, so none of these payloads may make the
    daemon COMPOSE a deletion-count receipt -- they carry no status either,
    so they must fail loudly as NOT confirmed.
    """
    client = _make_client(delete_docs=AsyncMock(return_value=payload))
    tools = _tools(configured_env, mock_manager, client)
    delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
    out = await delete_tool.ainvoke({"doc_ids": ["a", "b", "c"]})
    assert "documents deleted" not in out, f"count receipt from a guessed key {payload!r}: {out!r}"
    assert "3 documents deleted" not in out, f"count receipt from a guessed key {payload!r}: {out!r}"
    assert "Error" in out, f"no error marker for {payload!r}: {out!r}"
    assert "NOT confirmed" in out, f"deletion not reported as unconfirmed {payload!r}: {out!r}"


@pytest.mark.asyncio
async def test_delete_docs_fork_async_shape_no_fabricated_count(configured_env, mock_manager):
    client = _make_client(delete_docs=AsyncMock(return_value={"status": "deletion_started", "message": "ok", "doc_id": "a, b"}))
    tools = _tools(configured_env, mock_manager, client)
    delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
    out = await delete_tool.ainvoke({"doc_ids": ["a", "b"]})
    assert "2 documents deleted" not in out


# ---------- end-to-end binding ----------
@pytest.mark.asyncio
async def test_end_to_end_doc_id_to_filepath_binding(configured_env, mock_manager):
    docs = [
        {"id": "doc7", "file_path": "binding.txt", "track_id": "t", "created_at": "2026-03-03", "status": "completed"},
    ]
    client = _make_client(track_status=AsyncMock(return_value={
        "track_id": "t", "documents": docs, "total_count": 1, "status_summary": {"completed": 1},
    }))
    tools = _tools(configured_env, mock_manager, client)
    track_tool = next(t for t in tools if t.name == "rag_track_status")
    out = await track_tool.ainvoke({"track_id": "t"})
    assert "doc7" in out
    assert "binding.txt" in out


# ---------- G1: no count AND no status -> loud failure, never a soft success ----------
@pytest.mark.asyncio
async def test_delete_docs_no_count_no_status_fails_loudly(configured_env, mock_manager):
    # An envelope with NEITHER a deleted count NOR a status field carries no
    # evidence of a successful deletion. The destructive tool must fail loudly
    # and must NEVER report "Deletion initiated.".
    for envelope in ({}, {"message": "request received"}):
        client = _make_client(delete_docs=AsyncMock(return_value=envelope))
        tools = _tools(configured_env, mock_manager, client)
        delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
        out = await delete_tool.ainvoke({"doc_ids": ["a"]})
        assert "Deletion initiated" not in out, f"soft success signal for envelope {envelope!r}: {out!r}"
        assert "Error" in out, f"no error marker for envelope {envelope!r}: {out!r}"
        assert "NOT confirmed" in out, f"deletion not reported as unconfirmed: {out!r}"
        assert "1 documents deleted" not in out, f"fabricated count for envelope {envelope!r}: {out!r}"


@pytest.mark.parametrize(
    "envelope",
    [
        {},
        {"message": "request received"},
        {"message": "deletion unsuccessful"},
        {"message": "not successful"},
        {"message": "without success"},
        {"message": "success: false"},
        {"message": "deletion completed; success: false"},
        {"message": "success count 0"},
        {"message": "deletion completed successfully"},
    ],
)
@pytest.mark.asyncio
async def test_delete_docs_no_count_no_status_fails_loudly_regardless_of_message(
    configured_env, mock_manager, envelope
):
    # STRICT MODE: no count + no status => ALWAYS the loud error, regardless
    # of the server message's prose ("success: false", "completed successfully",
    # ...). The message is quoted verbatim so nothing is hidden, but the tool
    # never asserts success based on parsing prose.
    client = _make_client(delete_docs=AsyncMock(return_value=envelope))
    tools = _tools(configured_env, mock_manager, client)
    delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
    out = await delete_tool.ainvoke({"doc_ids": ["a"]})
    assert "Error" in out, f"no error marker for envelope {envelope!r}: {out!r}"
    assert "NOT confirmed" in out, f"deletion not reported as unconfirmed: {out!r}"
    assert "Deletion initiated" not in out, f"soft success signal for envelope {envelope!r}: {out!r}"
    assert "reports success" not in out, f"prose treated as success for envelope {envelope!r}: {out!r}"
    if "message" in envelope:
        assert envelope["message"] in out, f"message not quoted verbatim for envelope {envelope!r}: {out!r}"


# ---------- G2: pagination present but the counts are absent ----------
@pytest.mark.asyncio
async def test_list_docs_pagination_present_totals_absent_says_absent(configured_env, mock_manager):
    payload = {
        "documents": [
            {"id": "d1", "status": "completed", "file_path": "x.md"},
        ],
        "pagination": {"page": 1, "page_size": 50},
    }
    client = _make_client(list_docs=AsyncMock(return_value=payload))
    tools = _tools(configured_env, mock_manager, client)
    list_tool = next(t for t in tools if t.name == "rag_list_docs")
    out = await list_tool.ainvoke({})
    # A default must never be presented as a count.
    assert "Total: 0" not in out, f"default presented as a count: {out!r}"
    assert "Total: (absent in server response)" in out, f"count absence not stated: {out!r}"
    assert "absent" in out.lower()


@pytest.mark.asyncio
async def test_list_docs_pagination_real_zero_total_is_a_count(configured_env, mock_manager):
    # The other half of G2: a server-reported 0 IS a count and must be relayed
    # as "Total: 0 documents" - it is not an absent count.
    payload = {
        "documents": [
            {"id": "d1", "status": "completed", "file_path": "x.md"},
        ],
        "pagination": {"page": 1, "page_size": 50, "total_count": 0},
    }
    client = _make_client(list_docs=AsyncMock(return_value=payload))
    tools = _tools(configured_env, mock_manager, client)
    list_tool = next(t for t in tools if t.name == "rag_list_docs")
    out = await list_tool.ainvoke({})
    assert "Total: 0 documents" in out, f"server-reported zero count not relayed: {out!r}"


# ---------- R-3: an omitted count must survive as ABSENT, not as 0 ----------
def _real_client_over(handler):
    """Build a REAL AsyncLightRAGClient whose transport is a local mock.

    No network: httpx.MockTransport answers every request in-process.
    """
    import httpx

    from daemon.rag.client import AsyncLightRAGClient
    from daemon.rag.config import RAGConfig

    config = RAGConfig.from_env()
    client = AsyncLightRAGClient(config)
    client._client = httpx.AsyncClient(
        base_url=config.base_url,
        timeout=httpx.Timeout(config.timeout),
        headers=client._build_headers(),
        transport=httpx.MockTransport(handler),
    )
    return client


@pytest.mark.asyncio
async def test_track_status_absent_total_count_survives_client_and_reaches_tool(
    configured_env, mock_manager
):
    """R-3 PIN: the omission survives the client and reaches the tool as ABSENT.

    The server omitted total_count. The client must not materialise it into 0
    (a plain ``int = 0`` default does exactly that, making every ``is not
    None`` presence check dead code), and the tool must SAY the count is
    absent instead of printing "Total: 0 documents".
    """
    import httpx

    def handler(request):
        return httpx.Response(
            200,
            json={"track_id": "t-absent", "documents": [], "status_summary": {}},
        )

    client = _real_client_over(handler)
    try:
        parsed = await client.track_status("t-absent")
        assert parsed.total_count is None, "client materialised the omission into 0"
        tools = _tools(configured_env, mock_manager, client)
        track_tool = next(t for t in tools if t.name == "rag_track_status")
        out = await track_tool.ainvoke({"track_id": "t-absent"})
    finally:
        await client.close()

    assert "Total: (absent in server response)" in out, f"count absence not stated: {out!r}"
    assert "Total: 0 documents" not in out, f"absence presented as a count: {out!r}"


@pytest.mark.asyncio
async def test_track_status_real_zero_total_is_still_a_count(configured_env, mock_manager):
    """The other half of R-3: a server-attested 0 IS a count."""
    client = _make_client(
        track_status=AsyncMock(
            return_value={
                "track_id": "t-zero",
                "documents": [],
                "total_count": 0,
                "status_summary": {},
            }
        )
    )
    tools = _tools(configured_env, mock_manager, client)
    track_tool = next(t for t in tools if t.name == "rag_track_status")
    out = await track_tool.ainvoke({"track_id": "t-zero"})
    assert "Total: 0 documents" in out, f"server-reported zero count not relayed: {out!r}"
    assert "absent" not in out.lower(), f"attested zero reported as absent: {out!r}"


# ---------- SF2: malformed RAG responses must not escape as exceptions ----------
@pytest.mark.asyncio
async def test_delete_docs_malformed_json_response_returns_an_error_string(
    configured_env, mock_manager
):
    """HTTP 200 with a non-JSON body -> json.JSONDecodeError must not escape."""
    import httpx

    def handler(request):
        return httpx.Response(200, content=b"not-json")

    client = _real_client_over(handler)
    try:
        tools = _tools(configured_env, mock_manager, client)
        delete_tool = next(t for t in tools if t.name == "rag_delete_docs")
        out = await delete_tool.ainvoke({"doc_ids": ["a"]})
    finally:
        await client.close()

    assert "Error" in out, f"no error marker for a malformed response: {out!r}"
    assert "malformed RAG response" in out, f"malformed response not reported: {out!r}"


@pytest.mark.asyncio
async def test_list_docs_malformed_payload_returns_an_error_string(
    configured_env, mock_manager
):
    """Schema-invalid payload -> pydantic ValidationError must not escape."""
    import httpx

    def handler(request):
        return httpx.Response(
            200, json={"documents": "not-a-list", "total": "not-an-int"}
        )

    client = _real_client_over(handler)
    try:
        tools = _tools(configured_env, mock_manager, client)
        list_tool = next(t for t in tools if t.name == "rag_list_docs")
        out = await list_tool.ainvoke({})
    finally:
        await client.close()

    assert "Error" in out, f"no error marker for a malformed payload: {out!r}"
    assert "malformed RAG response" in out, f"malformed payload not reported: {out!r}"
