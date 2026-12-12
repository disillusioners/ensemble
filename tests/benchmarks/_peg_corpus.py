"""Synthetic corpus builder for the event-loop-peg benchmark harness.

Builds a representative blueprint corpus (N area blueprints, each with
T triggers carrying D-dimensional embeddings) and a representative
message load, so the harness measures the LIVE SHAPE of production
work rather than a microbenchmark.

All inputs are parameters with live-shape defaults; nothing here touches
the database, the network, or the live daemon.
"""

from __future__ import annotations

import random
from types import SimpleNamespace
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage


def build_blueprint_corpus(
    num_blueprints: int = 44,
    triggers_per_bp: int = 10,
    embedding_dim: int = 1536,
    seed: int = 42,
    query: str = "database migration common task",
) -> tuple[Any, list[tuple[Any, list[Any]]], list[float]]:
    """Return (core, candidates, query_embedding).

    ``candidates`` is a list of ``(blueprint, [trigger, ...])`` tuples
    matching the shape ``BlueprintMatcher.match`` consumes via
    ``repository.search_candidates``. Triggers carry ``query_text`` and
    ``embedding`` (a D-dim vector) exactly like production
    ``BlueprintTrigger`` rows.
    """
    rng = random.Random(seed)
    core = SimpleNamespace(
        id="core",
        name="core",
        kind="core",
        version=1,
        content="core conventions and project baseline guidance",
        file_refs=[],
        tags=[],
    )
    candidates: list[tuple[Any, list[Any]]] = []
    for i in range(num_blueprints):
        bp = SimpleNamespace(
            id=f"area-{i}",
            name=f"area blueprint {i}",
            kind="area",
            version=1,
            content=(
                f"content for area {i} covering topic {i % 7} "
                f"with keywords alpha beta gamma delta"
            ),
            file_refs=[],
            tags=[{"category": "topic", "value": f"topic-{i % 7}"}],
        )
        triggers = []
        for j in range(triggers_per_bp):
            vec = [rng.random() for _ in range(embedding_dim)]
            triggers.append(
                SimpleNamespace(
                    query_text=f"trigger phrase {i} {j} for area {i}",
                    embedding=vec,
                )
            )
        candidates.append((bp, triggers))
    # A deterministic query embedding of the requested dimensionality.
    q_rng = random.Random(seed + 1)
    query_vec = [q_rng.random() for _ in range(embedding_dim)]
    return core, candidates, query_vec


def build_messages(num_messages: int = 200, seed: int = 42) -> list[Any]:
    """Build a representative message load for ``estimate_messages_tokens``.

    Alternates human/ai turns with modest content so the estimator
    exercises both roles and per-message overhead.
    """
    rng = random.Random(seed)
    words = ["the", "quick", "brown", "fox", "database", "migration", "plan", "task"]
    out: list[Any] = []
    for i in range(num_messages):
        n = 20 + (i % 10)
        content = " ".join(rng.choice(words) for _ in range(n))
        if i % 2 == 0:
            out.append(HumanMessage(content=content))
        else:
            out.append(AIMessage(content=content))
    return out


__all__ = ["build_blueprint_corpus", "build_messages"]
