"""Image analysis tools for vision-capable agents.

Mirrors the closure-injection pattern of ``daemon.tools.chart_tools`` and
``daemon.tools.knowledge_tools``: ``create_image_tools(manager, current_instance_id)``
is invoked from ``create_instance_tools`` to assemble the per-instance tool list.
The generated ``explain_image`` tool delegates to the ``image-reader`` agent via
``invoke_agent_and_wait`` and returns the vision model's analysis of the image.
The ``image_save`` / ``image_list`` / ``image_get`` tools are the designer-agent
substrate (Phase 1 WP7/8/9) — they wrap ``daemon.services.tmp_image_store``
through ``manager.tmp_image_store`` so agents can save / list / read tagged
images with provenance and an optional ``protected`` retention class.
"""

import base64
import binascii
import ipaddress
import logging
import re
import socket
import stat
import uuid
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse

import httpx

from ._schema_registry import tool
from ._tool_registry import register_tool_category
from daemon.utils import invoke_agent_and_wait

if TYPE_CHECKING:
    from daemon.manager import InstanceManager

logger = logging.getLogger(__name__)

CATEGORY_NAME = "Image"
CATEGORY_DOC = """\
Image analysis tools for vision-capable agents.

explain_image() delegates to the image-reader agent which analyzes
images (URLs or local paths) and answers questions about them using a
vision-capable LLM.
"""

# Default timeout (seconds) for fetching remote image URLs. Kept shorter
# than the agent timeout (300s) so a stalled fetch fails fast and is
# surfaced as a tool error rather than tying up the worker.
_IMAGE_FETCH_TIMEOUT_S: float = 30.0

# Maximum number of HTTP redirects the URL fetcher will follow before
# failing. Each hop is re-validated against the SSRF guard so a malicious
# redirect chain cannot bypass the IP allow-list.
_MAX_REDIRECT_HOPS: int = 5

# Hard cap on bytes read from a URL or local path. Matches the cap
# enforced by MessageCreate.validate_images so we never produce a data
# URI that the downstream vision pipeline would later reject.
_MAX_IMAGE_BYTES: int = 10 * 1024 * 1024  # 10MB

# Magic byte signatures for format detection when Content-Type / file
# extension are missing or misleading. Indexes are absolute byte offsets.
_MAGIC_PNG: bytes = b"\x89PNG\r\n\x1a\n"
_MAGIC_JPEG: bytes = b"\xff\xd8\xff"
_MAGIC_GIF87: bytes = b"GIF87a"
_MAGIC_GIF89: bytes = b"GIF89a"
_MAGIC_RIFF: bytes = b"RIFF"
_MAGIC_WEBP: bytes = b"WEBP"

# Mapping of lowercase Content-Type values (parameterless) → format slug.
_CONTENT_TYPE_TO_FORMAT: dict[str, str] = {
    "image/png": "png",
    "image/jpeg": "jpeg",
    "image/jpg": "jpeg",
    "image/gif": "gif",
    "image/webp": "webp",
}

# Mapping of lowercase file extension (no leading dot) → format slug.
_EXT_TO_FORMAT: dict[str, str] = {
    "png": "png",
    "jpg": "jpeg",
    "jpeg": "jpeg",
    "gif": "gif",
    "webp": "webp",
}


def _ensure_public_url(url: str) -> tuple[str | None, str | None]:
    """Validate URL scheme and resolve hostname to reject non-public IPs.

    Resolves the hostname via ``socket.getaddrinfo`` and validates that every
    returned address is publicly routable, blocking internal ranges
    (private, loopback, link-local, reserved, unspecified, multicast).

    Note: This performs a pre-flight DNS resolution to block internal IPs.
    There is a small TOCTOU window between validation and the actual httpx
    connection (which re-resolves DNS). This is acceptable for an image
    analysis tool's threat model — a deliberate DNS-rebinding race against
    a one-shot image fetch is well below the bar of other risks the tool
    already accepts (malicious image content, redirects, etc.). Each
    redirect hop is re-validated to keep the SSRF guard tight.

    Used as the SSRF guard before any outbound HTTP request, including each
    hop of a manually-walked redirect chain.

    Returns:
        ``(url, None)`` on success, or ``(None, error_msg)`` on failure
        (bad scheme, unresolvable hostname, non-public IP).
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return None, f"Unsupported URL scheme: {parsed.scheme!r}. Only http/https are allowed."
    hostname = parsed.hostname
    if not hostname:
        return None, "URL has no hostname."
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        return None, f"Cannot resolve hostname: {hostname}"

    for info in infos:
        ip = str(info[4][0])
        try:
            ip_obj = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
            or ip_obj.is_multicast
        ):
            return None, f"Blocked: hostname {hostname} resolves to non-public IP {ip}"
    if not infos:
        return None, f"Cannot resolve hostname to a usable address: {hostname}"
    return url, None


async def _load_image_as_data_uri(image: str, base_dir: "str | None" = None) -> str:
    """Load an image from a URL or local path and return a base64 data URI.

    This is the SINGLE live implementation of the URL-vs-path dispatch
    rule — ``explain_image`` routes through it, so a change to the rule
    lands here and nowhere else.

    Accepts ``http://`` / ``https://`` URLs and filesystem paths. Format is
    detected from magic bytes first (the authoritative signal), then
    verified against the Content-Type header / URL extension / file
    extension hint — a mismatch is rejected so a server cannot smuggle
    a different payload past the vision model.

    Args:
        image: URL or local filesystem path to an image (png/jpeg/gif/webp).
        base_dir: Optional anchor used ONLY for RELATIVE local paths —
            normally the calling project's ``main_directory``. Never a
            boundary: absolute paths are read as-is, and a resolved target
            outside the anchor is read normally. When ``None`` (or blank)
            the process working directory anchors relative paths.

    Returns:
        A ``data:image/{format};base64,{base64_data}`` string ready to pass
        to ``invoke_agent_and_wait`` via its ``images`` parameter.

    Raises:
        ValueError: If the source string is empty, the format is unsupported,
            the URL cannot be reached, the URL resolves to a private/reserved
            IP, the image exceeds ``_MAX_IMAGE_BYTES``, or a local file is
            missing / not readable / not a regular file.
        httpx.HTTPError: If an HTTP fetch fails (timeout, connection error,
            non-2xx status). The caller catches and returns a tool error.
        OSError: If a local read fails (permissions, I/O). Caught by caller.
    """
    if not isinstance(image, str):
        raise ValueError(f"image must be a string, got {type(image).__name__}")
    image = image.strip()
    if not image:
        raise ValueError("image must be a non-empty URL or local path")

    lowered = image.lower()
    if lowered.startswith("http://") or lowered.startswith("https://"):
        return await _load_image_from_url(image)
    return _load_image_from_path(image, base_dir=base_dir)


async def _load_image_from_url(url: str) -> str:
    """Fetch a remote image and return a base64 data URI.

    Walks redirects manually (max ``_MAX_REDIRECT_HOPS``) so every hop can
    be re-validated against the SSRF guard before httpx connects. Uses the
    ORIGINAL URL on every hop — httpx derives TLS SNI from the URL netloc,
    so substituting the resolved IP (the previous approach) broke the
    SSL handshake. Each hop accepts a small DNS-rebinding window between
    validation and connect; this is the documented threat-model tradeoff.
    Uses ``client.stream`` + ``aiter_bytes`` with a running byte count so
    a hostile server cannot exhaust memory with an unbounded response.
    The ``follow_redirects`` flag is intentionally left at its default
    (``False``) — automatic redirects would skip URL validation on each
    hop and bypass the SSRF guard entirely.
    """
    timeout = httpx.Timeout(_IMAGE_FETCH_TIMEOUT_S, connect=10.0)
    current_url = url
    data = bytearray()
    final_response: httpx.Response | None = None

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        for hop in range(_MAX_REDIRECT_HOPS + 1):
            # SSRF guard: validate every hop (including the initial URL).
            # _ensure_public_url returns (url, None) on success.
            validated_url, err = _ensure_public_url(current_url)
            if err:
                raise ValueError(err)
            assert validated_url is not None  # for type-checkers

            async with client.stream("GET", validated_url) as response:
                is_redirect = response.status_code in (301, 302, 303, 307, 308)
                if is_redirect:
                    if hop >= _MAX_REDIRECT_HOPS:
                        await response.aclose()
                        raise ValueError(
                            f"Exceeded max redirect hops ({_MAX_REDIRECT_HOPS}) "
                            f"while fetching {url!r}"
                        )
                    location = response.headers.get("location")
                    await response.aclose()
                    if not location:
                        raise ValueError(
                            f"Redirect without Location header from {validated_url}"
                        )
                    # Resolve relative redirects against the current URL.
                    current_url = str(httpx.URL(validated_url).join(location))
                    continue

                response.raise_for_status()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > _MAX_IMAGE_BYTES:
                        await response.aclose()
                        raise ValueError(
                            f"Image exceeds maximum size of "
                            f"{_MAX_IMAGE_BYTES} bytes"
                        )
                final_response = response
                break

        if final_response is None:
            # Defensive guard: every iteration either redirected
            # (and would have raised) or broke out with a final
            # response. Reaching here means a logic bug.
            raise ValueError(
                f"No final response received after {_MAX_REDIRECT_HOPS} redirects"
            )

    fmt = _detect_format_from_magic_bytes(bytes(data))
    if fmt is None:
        raise ValueError(
            f"Could not determine image format for URL {url!r}: "
            "magic bytes did not match any supported format."
        )

    # Cross-check the magic-byte verdict against the URL/Content-Type hint
    # so a server claiming ``Content-Type: image/png`` cannot smuggle a
    # different payload (e.g. SVG, HTML, JS) past the vision model.
    hint = _detect_format_from_content_type(
        final_response.headers.get("content-type")
    ) or _detect_format_from_url(url)
    if hint and hint != fmt:
        raise ValueError(
            f"Format mismatch for {url!r}: magic bytes indicate "
            f"{fmt!r} but URL/Content-Type hint was {hint!r}"
        )

    b64 = base64.b64encode(bytes(data)).decode("ascii")
    return f"data:image/{fmt};base64,{b64}"


def _validate_local_path(
    path_str: str,
    base_dir: "str | None" = None,
) -> tuple[Path | None, str | None]:
    """Resolve ``path_str`` to an existing regular file (no confinement).

    The image tool reads ANY local path the daemon host can read — there is
    deliberately no directory confinement. This helper only settles the
    path itself:

    * a RELATIVE path is anchored at ``base_dir`` (a convenience anchor —
      normally the calling project's main directory); when ``base_dir`` is
      ``None`` or unusable the process working directory anchors it. The
      anchor is NOT a boundary: an absolute path, or a resolved target that
      lands outside the anchor, is read just as happily;
    * ``..`` is collapsed and symlinks are FOLLOWED by ``resolve(strict=True)``,
      so a link to a readable file is accepted exactly like the file itself;
    * the target must exist and be a regular file.

    Args:
        path_str: Path provided by the caller (relative or absolute).
        base_dir: Optional anchor used ONLY for relative paths (typically the
            calling project's ``main_directory``). Never a boundary.

    Returns:
        ``(resolved_path, None)`` on success, or ``(None, error_msg)`` if the
        path does not exist, cannot be resolved, or is not a regular file.
    """
    try:
        raw = Path(path_str).expanduser()
        if not raw.is_absolute() and isinstance(base_dir, str) and base_dir.strip():
            try:
                anchor = Path(base_dir).expanduser().resolve()
            except (OSError, RuntimeError, ValueError):
                anchor = None
            if anchor is not None:
                raw = anchor / raw

        resolved = raw.resolve(strict=True)
    except FileNotFoundError:
        return None, f"Image file does not exist: {path_str}"
    except (OSError, RuntimeError, ValueError) as exc:
        # ``RuntimeError`` covers a symlink loop; ``OSError`` covers the
        # rest (permission on a parent directory, I/O errors, path too
        # long); ``ValueError`` covers strings the OS refuses outright
        # (an embedded NUL byte raises from ``resolve`` with "embedded
        # null character"). All surface the honest error envelope —
        # never a raw raise.
        return None, f"Cannot resolve path {path_str!r}: {exc}"

    file_stat = resolved.stat()
    if not stat.S_ISREG(file_stat.st_mode):
        return None, f"Path is not a regular file: {path_str}"
    return resolved, None


def _load_image_from_path(
    path: str,
    base_dir: "str | None" = None,
) -> str:
    """Read a local image file and return a base64 data URI.

    Reads ANY local path the daemon host can read — there is no directory
    confinement. ``_validate_local_path`` settles existence, symlink
    resolution and regular-file shape; this function then applies the size
    cap and the magic-byte / extension MIME validation.

    Args:
        path: Filesystem path to the image (absolute, or relative to
            ``base_dir``).
        base_dir: Optional anchor for RELATIVE paths only (normally the
            calling project's main directory). Never a boundary — absolute
            paths and resolved targets outside the anchor are read normally.

    Returns:
        A ``data:image/{format};base64,{base64_data}`` string ready to pass
        to ``invoke_agent_and_wait`` via its ``images`` parameter.

    Raises:
        ValueError: If the file does not exist, is not a regular file,
            exceeds ``_MAX_IMAGE_BYTES``, or the magic-byte / extension
            check fails.
        OSError: If the read fails (permissions, I/O). Caught by caller.
    """
    resolved, err = _validate_local_path(path, base_dir)
    if err:
        raise ValueError(err)
    assert resolved is not None  # for type-checkers

    file_stat = resolved.stat()
    if file_stat.st_size > _MAX_IMAGE_BYTES:
        raise ValueError(
            f"Image file exceeds maximum size of {_MAX_IMAGE_BYTES} bytes: {path}"
        )

    data = resolved.read_bytes()
    if not data:
        raise ValueError(f"Image file is empty: {path}")

    fmt = _detect_format_from_magic_bytes(data)
    if fmt is None:
        raise ValueError(
            f"Could not determine image format for {path!r}: "
            "magic bytes did not match any supported format."
        )

    hint = _detect_format_from_extension(resolved.suffix)
    if hint and hint != fmt:
        raise ValueError(
            f"Format mismatch for {path!r}: magic bytes indicate "
            f"{fmt!r} but extension hint was {hint!r}"
        )

    b64 = base64.b64encode(data).decode("ascii")
    return f"data:image/{fmt};base64,{b64}"


def _detect_format_from_content_type(content_type: str | None) -> str | None:
    """Map a Content-Type header value to a format slug, or ``None``."""
    if not content_type:
        return None
    primary = content_type.split(";", 1)[0].strip().lower()
    return _CONTENT_TYPE_TO_FORMAT.get(primary)


def _detect_format_from_url(url: str) -> str | None:
    """Map a URL's path extension to a format slug, or ``None``."""
    path = urlparse(url).path
    return _detect_format_from_extension(Path(path).suffix)


def _detect_format_from_extension(suffix: str) -> str | None:
    """Map a file extension (with or without leading dot) to a format slug."""
    if not suffix:
        return None
    return _EXT_TO_FORMAT.get(suffix.lower().lstrip("."))


def _detect_format_from_magic_bytes(data: bytes) -> str | None:
    """Detect image format from the file's leading magic bytes."""
    if not data:
        return None
    if data.startswith(_MAGIC_PNG):
        return "png"
    if data.startswith(_MAGIC_JPEG):
        return "jpeg"
    if data.startswith(_MAGIC_GIF87) or data.startswith(_MAGIC_GIF89):
        return "gif"
    # WebP: ``RIFF`` header at offset 0 with ``WEBP`` at offset 8.
    if len(data) >= 12 and data.startswith(_MAGIC_RIFF) and data[8:12] == _MAGIC_WEBP:
        return "webp"
    return None


def create_image_tools(manager: "InstanceManager", current_instance_id: str) -> list:
    """Create image analysis + substrate tools with injected manager reference.

    Args:
        manager: The InstanceManager instance to use for operations.
        current_instance_id: The ID of the current instance (used as parent
            for the spawned image-reader instance + the calling-agent id
            source for ``image_save`` auto-stamping).

    Returns:
        List of tool functions: ``[explain_image, image_save, image_list,
        image_get]``. The three new tools are the agent-facing substrate
        (Phase 1 designer-agent WP7/8/9); ``explain_image`` is the
        pre-existing analysis delegation. The new tools share the
        ``"image"`` category with ``explain_image`` and all are
        available to any agent with the image category in
        ``tools.allow``.
    """

    def _get_project_id() -> str | None:
        """Auto-inject project_id from instance context."""
        try:
            # Use _instance_repository directly - get_instance() returns
            # CompiledStateGraph, not metadata.
            instance_meta = manager._instance_repository.get(current_instance_id)
            if instance_meta and instance_meta.project_id:
                return instance_meta.project_id
        except Exception:
            pass
        return None

    def _get_caller_agent_id() -> str | None:
        """Resolve the calling agent's id from the active instance.

        Used by ``image_save`` to AUTO-STAMP ``provenance.source_agent``
        when the caller does not supply one explicitly. Returns
        ``None`` when the resolution path is broken (test stubs,
        partial-init daemon, missing repo row) so the downstream
        provenance stamp treats the missing tag as "no agent" rather
        than persisting an empty-string sentinel — the
        ``source_agent`` field follows the ``str | None = None``
        substrate convention (omitted == absent, never ``""``).
        """
        try:
            instance_meta = manager._instance_repository.get(current_instance_id)
            if instance_meta is None:
                return None
            agent_id = getattr(instance_meta, "agent_id", None)
            if isinstance(agent_id, str):
                return agent_id
            return None
        except Exception:
            return None

    def _get_project_base_dir() -> str | None:
        """Auto-inject the project's main directory as a relative-path anchor.

        ``explain_image`` reads ANY local path; this anchor exists ONLY so a
        caller's relative path (``shot.png``) still resolves somewhere
        predictable — the calling project's ``main_directory``. It is NOT a
        boundary: absolute paths and resolved targets outside it are read
        normally. Returns ``None`` when no project / no main directory
        resolves, and relative paths then anchor at the process cwd.
        """
        try:
            instance_meta = manager._instance_repository.get(current_instance_id)
            if instance_meta and instance_meta.project_id:
                project = manager._project_repository.get(instance_meta.project_id)
                if project is None:
                    return None
                main_directory = getattr(project, "main_directory", None)
                if isinstance(main_directory, str) and main_directory.strip():
                    return main_directory
        except Exception:
            pass
        return None

    @register_tool_category("image")
    @tool
    async def explain_image(
        image: str,
        question: str = "Describe this image in detail",
    ) -> str:
        """Analyze an image by delegating to the image-reader agent.

        Fetches the image bytes (URL — SSRF-guarded and capped at 10 MB —
        or ANY readable path on the daemon host; valid PNG/JPEG/GIF/WebP)
        and forwards them to the image-reader agent's vision-capable model
        with the question. A missing/unreadable path returns an honest
        load error, not a scope refusal.

        Args:
            image: URL (``http://`` / ``https://``) or local file path to an image.
            question: The question to answer about the image (default
                "Describe this image in detail").

        Returns:
            The image-reader agent's response; on failure a short
            ``"Error: ..."`` string — it never raises.
        """
        pid = _get_project_id()
        base_dir = _get_project_base_dir()

        # Load + base64-encode the image so the vision model actually sees
        # the bytes (URLs alone never reach the multimodal pipeline). All
        # errors are caught and surfaced as tool result strings so callers
        # can reason about them without exception handling. The URL-vs-path
        # dispatch lives in ``_load_image_as_data_uri`` (the single live
        # implementation); ``base_dir`` anchors relative paths only.
        try:
            image_data_uri = await _load_image_as_data_uri(
                image, base_dir=base_dir
            )
        except Exception as exc:
            logger.warning("Failed to load image for explain_image: %s", exc)
            return f"Error: Failed to load image {image!r}: {exc}"

        # Message body is just the question (+ optional project scope) —
        # the image is attached via the ``images`` parameter, never inline.
        image_message = question
        if pid:
            image_message += f"\nProject: {pid}"

        # Sanitize the instance name so a hostile URL/path cannot inject
        # weird characters (newlines, slashes, shell metacharacters) into
        # the spawned image-reader instance name.
        safe_image_name = re.sub(r"[^A-Za-z0-9._-]+", "_", image)[:30]
        instance_name = f"image-{safe_image_name}"

        # Invoke image-reader agent synchronously — the tool waits for the
        # vision model's analysis. Always returns ``(content, instance_id)``
        # tuple when ``return_instance_id=True``.
        result, child_instance_id = await invoke_agent_and_wait(
            manager=manager,
            agent_id="image-reader",
            message=image_message,
            project_id=pid,
            parent_id=current_instance_id,
            instance_name=instance_name,
            images=[image_data_uri],
            timeout=300.0,
            return_instance_id=True,
        )

        # Handle error results — ``invoke_agent_and_wait`` returns
        # ``"Error: ..."`` on failure / timeout when ``return_instance_id``
        # is True we still get the tuple; collapse to a single string for
        # the tool response. A ``None`` content means the agent never
        # produced a result (e.g. hard timeout during cleanup).
        if result is None:
            return "Error: image-reader agent timed out or failed. Try a different image or question."
        return result

    explain_image._full_doc_ = """\
Analyze an image by delegating to the image-reader agent.

Fetches the image (from a URL or local path), converts it to a
base64 data URI, and sends it to the image-reader agent along with
a question. The agent uses a vision-capable model to interpret the
image and answer the question. The image bytes — not just a URL
string — are forwarded, so the model can actually see the content.

URLs are validated against an SSRF guard (private/loopback IPs
rejected, redirects walked manually up to ``_MAX_REDIRECT_HOPS``
hops with each hop re-validated) and capped at 10 MB. A local path
may be ANY readable path on the daemon host — absolute or relative
(a relative path anchors at the calling project's main directory).
Local files are capped at 10 MB and must be a valid PNG/JPEG/GIF/
WebP. A nonexistent or unreadable path returns an honest load error,
not a scope refusal.

This tool is the ONLY route that gets image pixels read: it
fetches the bytes and attaches them to the vision model. Never
hand a bare path to the image-reader agent — it has no filesystem
access and cannot open one.

Args:
    image: URL (``http://`` / ``https://``) or local file path to an
        image. Supported formats: PNG, JPEG, GIF, WebP.
    question: The question to answer about the image. Defaults to
        "Describe this image in detail" which produces a thorough
        description; pass a more specific question to elicit a
        targeted answer.

Returns:
    The image-reader agent's response analyzing the image. On
    failure (load error, unsupported format, SSRF block, size cap
    exceeded, network error, agent timeout) the tool returns a
    short ``"Error: ..."`` string — it never raises.

Analyze an image by delegating to the image-reader agent.

Fetches the image (URL or local path), converts it to a base64 data
URI, and sends it to the image-reader agent along with a question.
The agent uses a vision-capable LLM to interpret the image and
answer the question. The image bytes — not just a URL string — are
forwarded, so the model can actually see the visual content.

The tool blocks until the agent produces its final response (default
``timeout`` = 300s) and returns the agent's text — a description,
answer, or analysis — directly to the caller.

URLs are validated against an SSRF guard (private/loopback IPs are
rejected and redirects are walked manually up to ``_MAX_REDIRECT_HOPS``
hops with each hop re-validated). Both URLs and local paths are
capped at ``_MAX_IMAGE_BYTES`` (10 MB). A local path may be ANY
readable path on the daemon host — absolute, or relative (a relative
path anchors at the calling project's main directory). A nonexistent
or unreadable path returns an honest ``file not found`` / ``unreadable``
error, never a scope refusal. Format is detected from magic bytes
first, then verified against the Content-Type header / URL extension
/ file extension hint.

This tool is the ONLY route that gets image pixels read: it fetches
the bytes and attaches them to the vision model. Never hand a bare
path to the image-reader agent — it has no filesystem access and
cannot open one.

Args:
    image: URL (``http://`` / ``https://``) or local file path to an
        image. Supported formats: PNG, JPEG, GIF, WebP.
    question: The question to answer about the image. Defaults to
        "Describe this image in detail" which produces a thorough
        description. Try more specific questions to elicit targeted
        answers ("What is the error message on line 3?", "How many
        people are in this diagram?", "Summarize the architecture in
        this flowchart.").

Returns:
    image-reader agent's response analyzing the image. On failure
    (load error, unsupported format, SSRF block, network error,
    agent timeout) the tool returns a short ``"Error: ..."`` string
    — it never raises.

Example:
    >>> # Analyze a remote image:
    >>> explain_image("https://example.com/chart.png", "Summarize this chart.")

    >>> # Analyze a local image:
    >>> explain_image("/tmp/screenshot.png", "What error is shown?")
"""
    explain_image._slim_doc_target = True

    # ==================================================================
    # Designer-agent substrate (Phase 1 WP7/8/9): image_save /
    # image_list / image_get — agent-facing surface over the
    # daemon-side tmp_images store.
    #
    # Unlike ``explain_image`` (which reads a caller-named path through
    # the tool), these tools run DAEMON-SIDE with full ``data_dir``
    # access via ``manager.tmp_image_store``. The distinction is
    # deliberate — see ``agents/designer/tools_note.md`` (WP4):
    # ``explain_image`` reads bytes the agent already has a reference
    # to; ``image_*`` writes to + reads from the canonical image
    # substrate that ships with the daemon (the same store the HTTP
    # router uses). Routing ``image_save`` through the project's main
    # directory would mean the wire-up for path→data-URI pixels-at-dispatch
    # had to be re-invented inside the agent, defeating the WP10 bridge.
    #
    # All three tools fail closed: a missing / unavailable store
    # surfaces a short ``"Error: ..."`` string so the agent can
    # reason about the failure without exception handling. They
    # never raise.
    # ==================================================================

    _ID_REGEX = re.compile(r"^[a-f0-9]{32}$")

    def _get_store():
        """Resolve the daemon-side ``TmpImageStore`` via the manager.

        Returns ``None`` when the lifespan did not wire the store
        (test stubs, partial-init daemon, store boot failure). Each
        tool checks the result and surfaces an explicit
        ``"Error: tmp-image store not initialized"`` — mirrors the
        503 contract the HTTP router uses for the same condition.
        """
        try:
            return manager.tmp_image_store
        except Exception:
            return None

    def _validate_id(image_id: str) -> str | None:
        """Return the canonical 32-hex id or ``None`` on any non-conforming shape.

        Same enforcement as the HTTP router
        (``daemon/routers/tmp_images.py:183-204``) — no ``/`` /
        ``..``, no control chars, only lowercase hex. Used by
        ``image_get`` (which accepts user-supplied ids) so a bad
        shape never reaches the store's path-traversal regex.
        """
        if not isinstance(image_id, str):
            return None
        return image_id if _ID_REGEX.match(image_id) else None

    @register_tool_category("image")
    @tool
    def image_save(
        content_b64: str,
        content_type: str,
        feature: str | None = None,
        page: str | None = None,
        version: str | None = None,
        source_agent: str | None = None,
        retention_class: str = "normal",
    ) -> str:
        """Save an image to the daemon-side tmp_images substrate.

        Persists raw base64 ``content_b64`` (no ``data:`` URI prefix) with
        ``content_type`` + provenance tags (``feature`` / ``page`` /
        ``version`` / ``source_agent``) and ``retention_class`` (``normal`` /
        ``protected``), returning a JSON record the caller can dispatch into
        ``image_get`` / ``image_list``. ``source_agent`` is auto-stamped from
        the calling agent when omitted.

        Args:
            content_b64: Raw base64 payload of the image bytes (no ``data:`` prefix).
            content_type: MIME of the image (e.g. ``"image/png"``).
            feature: Optional provenance tag (e.g. ``"checkout"``).
            page: Optional provenance tag (e.g. ``"home"``).
            version: Optional provenance tag (version string / spec SHA).
            source_agent: Optional provenance tag; ``None`` (default) auto-stamps
                the calling agent's id.
            retention_class: ``"normal"`` (default, sweep-eligible) or
                ``"protected"`` (exempt from the sweep).

        Returns:
            A JSON-encoded record on success; any save-time failure surfaces a
            short ``"Error: ..."`` string (``result.startswith("Error:")``) —
            the tool never raises.
        """
        import json as _json
        from daemon.services.tmp_image_store import (
            TmpImageStoreFull as _TmpImageStoreFull,
        )

        store = _get_store()
        if store is None:
            return "Error: tmp-image store not initialized"

        # Validate retention_class early (no store round-trip on
        # bad input).
        if retention_class not in ("normal", "protected"):
            return (
                f"Error: retention_class must be 'normal' or 'protected', "
                f"got {retention_class!r}"
            )

        # Decode — tolerate whitespace in the base64 stream the way
        # browsers / image encoders emit.
        try:
            decoded = base64.b64decode(content_b64, validate=False)
        except (binascii.Error, ValueError) as exc:
            return f"Error: content_b64 is not valid base64: {exc}"
        if not decoded:
            return "Error: content_b64 decoded to 0 bytes"
        # content_type must be a non-empty string; we do NOT enforce
        # a known-MIME allowlist (the store + HTTP GET serve it
        # verbatim), but empty / wrong-type inputs should fail
        # loudly with a clean message rather than persisting garbage.
        if not isinstance(content_type, str) or not content_type.strip():
            return "Error: content_type must be a non-empty string"

        # Auto-stamp source_agent from the calling instance when
        # the caller did not supply one. The resolved id is a
        # string OR ``None`` (resolution failure → no provenance tag
        # rather than crashing the save). The ``str | None = None``
        # convention is honored — empty-string sentinel was retired
        # (P2 wave-1 cleanup rider); a missing tag now drops the
        # ``provenance`` entry entirely (the
        # ``if resolved_source_agent is not None`` guard below
        # skips the stamp).
        resolved_source_agent = source_agent
        if resolved_source_agent is None:
            resolved_source_agent = _get_caller_agent_id()
        provenance: dict[str, str] | None = None
        if any(v is not None for v in (feature, page, version, resolved_source_agent)):
            provenance = {}
            if feature is not None:
                provenance["feature"] = str(feature)
            if page is not None:
                provenance["page"] = str(page)
            if version is not None:
                provenance["version"] = str(version)
            if resolved_source_agent is not None:
                provenance["source_agent"] = str(resolved_source_agent)

        try:
            image_id = uuid.uuid4().hex
            record = store.save(
                image_id,
                decoded,
                content_type,
                provenance=provenance,
                retention_class=retention_class,
            )
        except _TmpImageStoreFull as exc:
            return f"Error: tmp-image store is full: {exc}"
        except FileExistsError as exc:
            # O_EXCL collision — vanishingly rare with uuid4 hex;
            # surfaced so the caller can retry or surface upstream.
            return f"Error: tmp-image id collision: {exc}"
        except OSError as exc:
            return f"Error: tmp-image save failed: {exc}"

        return _json.dumps(
            {
                "image_id": record.image_id,
                "content_type": record.content_type,
                "size_bytes": record.size_bytes,
                "uploaded_at": record.uploaded_at,
                "sha256_hex": record.sha256_hex,
                "provenance": record.provenance,
                "retention_class": record.retention_class,
            },
            sort_keys=True,
        )

    image_save._full_doc_ = """\
Save an image to the daemon-side tmp_images substrate.

Persists ``content_b64`` (raw base64 — no ``data:`` URI prefix,
no whitespace) under ``<data_dir>/tmp_images/<uuid4 hex>`` and
writes the sidecar with the supplied provenance + retention
class. Returns the new image id + a structured record the
caller can dispatch into ``image_get`` / ``image_list``.

FAILURE CONTRACT: any save-time error (decode failure, store
not initialized, cap exhausted, O_EXCL collision — vanishingly
rare, invalid retention class) is surfaced as a
short ``"Error: ..."`` string. The tool never raises so the
agent can ``if result.startswith("Error:")`` cleanly.

Args:
    content_b64: Raw base64 payload of the image bytes. NO
        ``data:image/png;base64,`` prefix; pass only the
        base64 string. Decoded once server-side via
        ``base64.b64decode``; whitespace (``\\n`` / ``\\r`` /
        spaces) is tolerated between bytes.
    content_type: MIME of the image (e.g. ``"image/png"``).
        Stored in the sidecar verbatim — the GET endpoint
        serves it as ``Content-Type``.
    feature: Optional provenance tag (e.g. ``"checkout"``,
        ``"settings"``). Stored in the sidecar under
        ``provenance.feature`` so ``image_list(feature=...)``
        can find rows by this key.
    page: Optional provenance tag (e.g. ``"home"``,
        ``"results"``). Same provenance contract as
        ``feature``.
    version: Optional provenance tag (version string / spec
        SHA / etc.). Same provenance contract as ``feature``.
    source_agent: Optional provenance tag identifying the
        authoring agent. When ``None`` (the default), the
        tool AUTO-STAMPS it with the calling agent's id
        resolved from the active instance — agents do NOT
        need to remember their own id. Pass an explicit
        string to override (e.g. to tag a baseline captured
        on behalf of another agent).
    retention_class: ``"normal"`` (default, eligible for
        the periodic sweep) or ``"protected"`` (WP9, exempt
        from the sweep). ``"protected"`` is for design
        baselines that must survive past the 30-day window
        while a project is active. Release path: a follow-up
        ``image_save`` call (or any new save carrying the
        same id — but IDs are uuid4, so the practical
        release path is a project-close sweep note:
        explicit re-save on the same bytes is not possible
        since ids are collision-resistant random). The cap
        still counts protected bytes — exhaustion raises
        ``TmpImageStoreFull`` and the tool returns
        ``"Error: tmp-image store is full"`` instead of
        silently evicting.

Returns:
    A JSON-encoded dict on success::

        {
          "image_id": "<32 hex>",
          "content_type": "image/png",
          "size_bytes": 12345,
          "uploaded_at": "<ISO-8601>",
          "sha256_hex": "<full hex>",
          "provenance": {
            "feature": "...",
            "page": "...",
            "version": "...",
            "source_agent": "..."
          },
          "retention_class": "normal" | "protected"
        }

    Or a short ``"Error: ..."`` string on failure.
"""
    image_save._slim_doc_target = True

    @register_tool_category("image")
    @tool
    def image_list(
        feature: str | None = None,
        page: str | None = None,
        version: str | None = None,
        source_agent: str | None = None,
        retention_class: str | None = None,
    ) -> str:
        """List substrate entries matching the supplied provenance filter.

        ``None`` = no constraint on that field; ``feature`` / ``page`` /
        ``version`` / ``source_agent`` match that ``provenance`` key
        (untagged entries match no non-``None`` filter);
        ``retention_class`` filters ``"normal"`` / ``"protected"``.
        Torn-sidecar entries are omitted.

        Args:
            feature / page / version / source_agent: Optional provenance
                filters (each ``None`` = no constraint on that field).
            retention_class: Optional ``"normal"`` / ``"protected"`` filter.

        Returns:
            JSON list of records; empty list when nothing matches;
            ``"Error: tmp-image store not initialized"`` when the store is
            unwired.
        """
        import json as _json

        store = _get_store()
        if store is None:
            return "Error: tmp-image store not initialized"
        if retention_class is not None and retention_class not in (
            "normal",
            "protected",
        ):
            return (
                f"Error: retention_class must be 'normal', 'protected', "
                f"or None; got {retention_class!r}"
            )

        try:
            records = store.list_records(
                feature=feature,
                page=page,
                version=version,
                source_agent=source_agent,
                retention_class=retention_class,
            )
        except OSError as exc:
            return f"Error: tmp-image list failed: {exc}"

        # Serialize to plain dicts (json.dumps can't serialize the
        # frozen dataclass directly; projections match the
        # ``image_save`` return shape).
        out = [
            {
                "image_id": r.image_id,
                "content_type": r.content_type,
                "size_bytes": r.size_bytes,
                "uploaded_at": r.uploaded_at,
                "sha256_hex": r.sha256_hex,
                "provenance": r.provenance,
                "retention_class": r.retention_class,
            }
            for r in records
        ]
        return _json.dumps(out, sort_keys=True)

    image_list._full_doc_ = """\
List substrate entries matching the supplied provenance filter.

Filter semantics (mirrors the store's ``list_records``):

* Each ``None`` key = no constraint on that field.
* ``feature`` / ``page`` / ``version`` / ``source_agent``
  match against the matching ``provenance`` key.
  Entries WITHOUT provenance cannot satisfy a non-``None``
  constraint — they are not tagged X.
* ``retention_class`` matches the top-level field
  (``"normal"`` or ``"protected"``). ``None`` = any class.

TORN-SIDECAR EXCLUSION (matches the sweep's orphan view):
an entry whose sidecar is missing / unreadable / invalid
is OMITTED from the result — same 404-style miss the GET
endpoint enforces, never a partial record.

Args:
    feature: Optional provenance filter.
    page: Optional provenance filter.
    version: Optional provenance filter.
    source_agent: Optional provenance filter.
    retention_class: Optional class filter (``"normal"`` or
        ``"protected"``). ``None`` = no class constraint.

Returns:
    JSON-encoded list of dicts on success, each shaped::

        {
          "image_id": "<32 hex>",
          "content_type": "image/png",
          "size_bytes": 12345,
          "uploaded_at": "<ISO-8601>",
          "sha256_hex": "<full hex>",
          "provenance": {<as stored> | null},
          "retention_class": "normal" | "protected"
        }

    Empty list when no entries match. On store-not-wired,
    returns ``"Error: tmp-image store not initialized"``.
"""
    image_list._slim_doc_target = True

    @register_tool_category("image")
    @tool
    def image_get(image_id: str) -> str:
        """Fetch one substrate entry — bytes + MIME + provenance.

        The MIME comes from the sidecar record (blobs are extensionless; never
        extension-guessed). Returns base64-encoded bytes (no ``data:`` URI
        prefix).

        Args:
            image_id: 32-hex char id from a prior ``image_save`` /
                ``image_list``; non-conforming shapes are rejected
                without touching the filesystem.

        Returns:
            JSON dict with ``image_id``, ``content_type``, ``content_b64``;
            ``"Error: tmp-image not found: ..."`` for a missing / torn entry.
        """
        import json as _json
        from daemon.services.tmp_image_store import (
            TmpImageNotFound as _TmpImageNotFound,
        )

        store = _get_store()
        if store is None:
            return "Error: tmp-image store not initialized"
        canonical_id = _validate_id(image_id)
        if canonical_id is None:
            return (
                f"Error: image_id must match ^[a-f0-9]{{32}}$; got {image_id!r}"
            )

        try:
            record = store.open_full(canonical_id)
        except _TmpImageNotFound as exc:
            return f"Error: tmp-image not found: {exc}"

        try:
            blob = (store.dir / canonical_id).read_bytes()
        except OSError as exc:
            # Path-traversal defenses aside, the blob can still
            # vanish in a FE DELETE ∥ sweep race; surface a clean
            # miss.
            return f"Error: tmp-image blob unreadable: {canonical_id} ({exc})"

        return _json.dumps(
            {
                "image_id": record.image_id,
                "content_type": record.content_type,
                "content_b64": base64.b64encode(blob).decode("ascii"),
                "size_bytes": record.size_bytes,
                "uploaded_at": record.uploaded_at,
                "sha256_hex": record.sha256_hex,
                "provenance": record.provenance,
                "retention_class": record.retention_class,
            },
            sort_keys=True,
        )

    image_get._full_doc_ = """\
Fetch one substrate entry — bytes + MIME + provenance.

The MIME comes from the SIDECAR RECORD — blobs are
extensionless (architect risk #7 ruling; the filename
suffix would leak the underlying MIME to an attacker).
Never extension-guessed.

Returns base64-encoded bytes (no ``data:`` URI prefix) so
the caller can compose a vision dispatch or pipe the
bytes into another tool without a second decode hop.

Args:
    image_id: 32-hex char id returned by a prior
        ``image_save`` (or from a ``image_list`` query).
        Same regex enforcement as the HTTP router: any
        non-conforming shape is rejected without touching
        the filesystem.

Returns:
    JSON-encoded dict on success::

        {
          "image_id": "<32 hex>",
          "content_type": "image/png",
          "content_b64": "<raw base64 of the bytes>",
          "size_bytes": 12345,
          "uploaded_at": "<ISO-8601>",
          "sha256_hex": "<full hex>",
          "provenance": {<as stored> | null},
          "retention_class": "normal" | "protected"
        }

    ``"Error: tmp-image not found: ..."`` for a missing /
    torn entry (404-style — the cap-shape sidecar path
    reads as missing, never a stack trace).
"""
    image_get._slim_doc_target = True

    return [explain_image, image_save, image_list, image_get]
