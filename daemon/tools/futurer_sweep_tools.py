"""The ``futurer-sweep`` category — the ari-only sweep tick tool.

ONE tool: ``futurer_sweep_tick``.

Built ONLY for ``agent_id == "ari"`` (mirror of the futurer-history
factory gate). The tool body runs the sweep tick and returns a bounded
JSON string. Never raises.
"""
from __future__ import annotations

import json
import logging
from typing import Annotated, Any

from pydantic import BaseModel, Field

from ._schema_registry import tool
from ._tool_registry import register_tool_category

logger = logging.getLogger(__name__)

CATEGORY_KEY = "futurer-sweep"


class FuturerSweepTickInput(BaseModel):
    """No parameters — the tick takes no arguments."""


def create_futurer_sweep_tools(
    manager: Any,
    *,
    current_instance_id: str = "",
    agent_id: str = "",
    agent_tag: str | None = None,
) -> list:
    """Build the sweep tick tool for one instance.

    FACTORY GATE: built ONLY for ``agent_id == "ari"``. Every other
    caller gets an EMPTY list.
    """
    if agent_id != "ari":
        return []

    @register_tool_category(CATEGORY_KEY)
    @tool(args_schema=FuturerSweepTickInput)
    async def futurer_sweep_tick() -> str:
        """Run one futurer sweep tick. Returns a bounded JSON status."""
        try:
            from daemon.services.futurer_sweep.sweep import run_tick

            status = await run_tick(manager)
            try:
                return status.to_json()
            except Exception:  # noqa: BLE001
                return json.dumps({"status": str(status)})
        except Exception as exc:  # noqa: BLE001 — never raise out of the tool
            logger.exception("futurer_sweep_tick failed")
            return json.dumps({"status": "TICK_ERROR", "detail": f"{type(exc).__name__}: {exc}"})

    return [futurer_sweep_tick]


def create_futurer_sweep_tools_if_available(
    manager, current_instance_id: str, agent_id: str, agent_tag: str | None = None
) -> list:
    """Create the sweep tick tool when applicable."""
    # No service gate beyond the factory gate; keep the same shape as
    # the sibling *_if_available factories.
    return create_futurer_sweep_tools(
        manager,
        current_instance_id=current_instance_id,
        agent_id=agent_id,
        agent_tag=agent_tag,
    )
