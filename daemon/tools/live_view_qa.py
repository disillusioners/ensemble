"""``view_qa_*`` tools — publish + read an interactive Q&A live view.

The agent supplies STRUCTURED QUESTIONS; the daemon renders the page.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import os
import secrets
import tempfile
from typing import TYPE_CHECKING, Annotated, Any

from pydantic import BaseModel, Field

from ._schema_registry import tool
from ._tool_registry import register_tool_category
from .views_auth import VIEW_QA_AGENTS, _is_views_authorized

if TYPE_CHECKING:
    from daemon.manager import InstanceManager

logger = logging.getLogger(__name__)

CATEGORY_NAME = "Interactive Live Views (Q&A)"
REPORTS_ROOT_NAME = "reports"
REQUIRED_EXTENSION = "html"
MAX_TITLE_LENGTH = 200
VALID_ANSWER_TYPES = {"single", "multi", "text"}


def _error(msg: str) -> str:
    return f"Error: {msg}"


def _resolve_interactive_service(manager: "InstanceManager"):
    service = getattr(manager, "live_view_interactive_service", None)
    if service is None:
        service = getattr(manager, "_live_view_interactive_service", None)
    if service is None:
        try:
            mod = importlib.import_module(
                "daemon.services.live_view_interactive_service"
            )
        except Exception:
            return None, "interactive live-view service module unavailable"
        engine = getattr(manager, "engine", None)
        if engine is None:
            engine = getattr(manager, "_engine", None)
        if engine is not None and hasattr(mod, "LiveViewInteractiveService"):
            try:
                service = mod.LiveViewInteractiveService(engine)
            except Exception as exc:
                return None, f"interactive service unavailable: {type(exc).__name__}"
    if service is None:
        # still try module import to honor lazy-import contract
        try:
            importlib.import_module("daemon.services.live_view_interactive_service")
        except Exception:
            return None, "interactive live-view service module unavailable"
        return None, "interactive live-view service not initialized"
    return service, None


def _resolve_passcode_service(manager):
    service = getattr(manager, "_view_passcode_service", None)
    if service is None:
        service = getattr(manager, "view_passcode_service", None)
    return service


def _resolve_live_views_service(manager):
    return getattr(manager, "live_views_service", None)


def _validate_questions(questions: Any) -> str | None:
    if not isinstance(questions, list) or not questions:
        return "questions must be a non-empty list"
    for i, q in enumerate(questions):
        if not isinstance(q, dict):
            return f"question {i} must be an object"
        text = q.get("text")
        if not isinstance(text, str) or not text.strip():
            return f"question {i} missing text"
        qtype = q.get("type")
        if qtype not in VALID_ANSWER_TYPES:
            return f"question {i} has invalid type {qtype!r}"
        required = q.get("required", False)
        if not isinstance(required, bool):
            return f"question {i} required must be bool"
        options = q.get("options", None)
        recommended = q.get("recommended", None)
        if qtype in ("single", "multi"):
            if not isinstance(options, list) or not options:
                return f"question {i} options must be a non-empty list"
            if not all(isinstance(o, str) for o in options):
                return f"question {i} options must be strings"
        else:
            if options is not None:
                return f"question {i} text question must have options null"
        if recommended is not None:
            if not isinstance(recommended, str):
                return f"question {i} recommended must be str"
            if not (isinstance(options, list) and recommended in options):
                return f"question {i} recommended not in options"
    return None


class ViewQaPublishInput(BaseModel):
    path: Annotated[str, Field(description="Relative path under reports root.")]
    title: Annotated[str, Field(description="Human label (1-200 chars).")]
    questions: Annotated[list, Field(description="List of question dicts.")]
    overwrite: Annotated[bool, Field(default=False)] = False


class ViewQaViewIdInput(BaseModel):
    view_id: Annotated[str, Field(description="The view id.")]


class ViewQaNotifyInput(BaseModel):
    view_id: Annotated[str, Field(description="The view id.")]
    message: Annotated[str, Field(default="")] = ""


def create_live_view_qa_tools(manager, *, current_instance_id="", agent_id=""):
    caller_agent_id = agent_id or ""
    caller_instance_id = current_instance_id or ""

    @register_tool_category("view-qa")
    @tool(args_schema=ViewQaPublishInput)
    async def view_qa_publish(
        path: Annotated[str, Field(description="Relative path.")],
        title: Annotated[str, Field(description="Title.")],
        questions: Annotated[list, Field(description="Questions.")],
        overwrite: Annotated[bool, Field(default=False)] = False,
    ) -> str:
        """Publish an interactive Q&A live view."""
        if not _is_views_authorized(caller_agent_id, VIEW_QA_AGENTS):
            return _error(
                "view_qa_publish is restricted to the 'ari' agent — "
                f"this call came from agent {caller_agent_id!r}."
            )

        # lazy import
        try:
            importlib.import_module("daemon.services.live_view_interactive_service")
        except Exception:
            return _error("interactive live-view service module unavailable")

        from daemon.services.live_views import (
            MAX_SERVED_BYTES,
            PUBLIC_NAMESPACE,
            extension_for,
            is_well_formed_rel_path,
        )

        service_interactive, err = _resolve_interactive_service(manager)
        if err:
            return _error(err)
        live_views_service = _resolve_live_views_service(manager)
        if live_views_service is None:
            return _error("live-views service not initialized")
        if not live_views_service.enabled():
            return _error("live-views subsystem is disabled")
        reports_root = live_views_service.root_path(REPORTS_ROOT_NAME)
        if reports_root is None:
            return _error("reports storage is not configured")

        if not isinstance(path, str) or not path.strip():
            return _error("path must be a non-empty string")
        if not isinstance(title, str) or not title.strip():
            return _error("title must be a non-empty string")
        if len(title) > MAX_TITLE_LENGTH:
            return _error(f"title too long (max {MAX_TITLE_LENGTH})")
        qerr = _validate_questions(questions)
        if qerr:
            return _error(qerr)

        rel = path.strip()
        if "%" in rel:
            return _error(f"percent-encoded path {rel!r} is not writable")
        if not is_well_formed_rel_path(rel):
            return _error(f"malformed path {rel!r}")
        ext = extension_for(rel)
        if ext == "":
            rel = f"{rel}.{REQUIRED_EXTENSION}"
        elif ext != REQUIRED_EXTENSION:
            return _error(f"only .{REQUIRED_EXTENSION} pages allowed (got {rel!r})")

        try:
            root_resolved = reports_root.resolve()
            target = (root_resolved / rel).resolve()
        except OSError:
            return _error("could not resolve the reports storage path")
        try:
            target.relative_to(root_resolved)
        except ValueError:
            return _error(f"path {rel!r} resolves outside the reports root")

        # create view
        try:
            view_id, write_token = service_interactive.create_view(
                root_name=REPORTS_ROOT_NAME,
                rel_path=rel,
                title=title,
                creator_agent_id=caller_agent_id,
                creator_instance_id=caller_instance_id,
            )
        except Exception as exc:
            return _error(f"failed to create view: {type(exc).__name__}")

        # define questions
        try:
            qids = service_interactive.define_questions(view_id, questions)
        except Exception as exc:
            # service error
            code = getattr(exc, "code", None)
            if code:
                return _error(f"{code}")
            return _error(f"failed to define questions: {type(exc).__name__}")

        # render
        from daemon.services.live_view_qa_render import render_interactive_page

        qspecs = []
        for qid, q in zip(qids, questions):
            spec = dict(q)
            spec["id"] = qid
            spec["type"] = q.get("type")
            qspecs.append(spec)
        try:
            html_doc = render_interactive_page(
                view_id=view_id, title=title, questions=qspecs, write_token=write_token
            )
        except ValueError as exc:
            return _error(str(exc))

        payload = html_doc.encode("utf-8")
        size = len(payload)
        if size > MAX_SERVED_BYTES:
            return _error(f"page is {size} bytes — cap {MAX_SERVED_BYTES}")

        existed = target.exists()
        if existed and not overwrite:
            return _error(f"{rel} already exists — pass overwrite=True")

        # atomic write
        try:
            parent = target.parent
            parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd, tmp_name = tempfile.mkstemp(dir=str(parent), prefix=".view_qa-", suffix=".tmp")
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp_name, target)
            finally:
                try:
                    os.unlink(tmp_name)
                except FileNotFoundError:
                    pass
        except OSError:
            return _error("could not write the page")

        # mint passcode
        passcode_service = _resolve_passcode_service(manager)
        if passcode_service is None:
            try:
                target.unlink()
            except OSError:
                pass
            return _error("view-passcode service not initialized")
        actor = caller_instance_id or None
        try:
            result = await asyncio.to_thread(
                passcode_service.mint, REPORTS_ROOT_NAME, rel, actor
            )
        except Exception as exc:
            try:
                target.unlink()
            except OSError:
                pass
            return _error(f"passcode service rejected: {type(exc).__name__}")

        public_url = live_views_service.build_public_url(REPORTS_ROOT_NAME, rel)
        if public_url is None:
            public_url = f"{live_views_service.public_base()}/views/public/{REPORTS_ROOT_NAME}/{rel}"

        out = (
            f"Public URL: {public_url}\n"
            f"Passcode: {result.passcode}\n"
            f"View ID: {view_id}\n"
            f"Questions: {len(questions)}\n"
            f"Title: {title}"
        )
        return out

    @register_tool_category("view-qa")
    @tool(args_schema=ViewQaViewIdInput)
    async def view_qa_answers(view_id: str) -> str:
        """Read saved answers for a view."""
        if not _is_views_authorized(caller_agent_id, VIEW_QA_AGENTS):
            return _error("not authorized")
        try:
            importlib.import_module("daemon.services.live_view_interactive_service")
        except Exception:
            return _error("interactive live-view service module unavailable")
        service, err = _resolve_interactive_service(manager)
        if err:
            return _error(err)
        try:
            state = service.read_state(view_id)
        except Exception as exc:
            code = getattr(exc, "code", None)
            if code:
                return _error(code)
            return _error(f"failed: {type(exc).__name__}")
        lines = [f"View ID: {state.get('view_id')}", f"Title: {state.get('title')}"]
        for q in state.get("questions", []):
            lines.append(
                f"Q{q.get('ordinal')}: {q.get('text')} "
                f"[{q.get('answer_type')}] required={q.get('required')} "
                f"answer={q.get('answer')!r} saved_at={q.get('saved_at')}"
            )
        commit = state.get("commit", {})
        lines.append(f"Commit: {commit.get('state')} committed_at={commit.get('committed_at')}")
        lines.append(f"Required: {state.get('required_answered')}/{state.get('required_total')} can_commit={state.get('can_commit')}")
        return "\n".join(lines)

    @register_tool_category("view-qa")
    @tool(args_schema=ViewQaNotifyInput)
    async def view_qa_notify(view_id: str, message: str = "") -> str:
        """Notify the creator."""
        if not _is_views_authorized(caller_agent_id, VIEW_QA_AGENTS):
            return _error("not authorized")
        try:
            importlib.import_module("daemon.services.live_view_interactive_service")
        except Exception:
            return _error("interactive live-view service module unavailable")
        service, err = _resolve_interactive_service(manager)
        if err:
            return _error(err)
        try:
            service.mark_notified(view_id)
        except Exception as exc:
            code = getattr(exc, "code", None)
            if code:
                return _error(code)
            return _error(f"failed: {type(exc).__name__}")
        return f"Notified: yes\nView ID: {view_id}"

    @register_tool_category("view-qa")
    @tool(args_schema=ViewQaViewIdInput)
    async def view_qa_rotate_token(view_id: str) -> str:
        """Rotate the write token."""
        if not _is_views_authorized(caller_agent_id, VIEW_QA_AGENTS):
            return _error("not authorized")
        try:
            importlib.import_module("daemon.services.live_view_interactive_service")
        except Exception:
            return _error("interactive live-view service module unavailable")
        service, err = _resolve_interactive_service(manager)
        if err:
            return _error(err)
        try:
            new_token = service.rotate_token(view_id)
        except Exception as exc:
            code = getattr(exc, "code", None)
            if code:
                return _error(code)
            return _error(f"failed: {type(exc).__name__}")
        return f"View ID: {view_id}\nNew Token: {new_token}"

    return [view_qa_publish, view_qa_answers, view_qa_notify, view_qa_rotate_token]


# Alias
create_view_qa_tools = create_live_view_qa_tools


__all__ = ["create_live_view_qa_tools", "create_view_qa_tools"]
