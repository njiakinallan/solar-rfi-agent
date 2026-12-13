"""Shared tool context and a registry describing every tool's inputs and outputs."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from agent.llm import OllamaClient
from config.settings import Settings
from knowledge_base.retrieval import Retriever


@dataclass
class ToolContext:
    """Dependencies a tool may use. ``llm`` is None when the local model is unavailable."""
    settings: Settings
    retriever: Retriever
    llm: OllamaClient | None = None


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    inputs: dict[str, str]
    output: str
    function: Callable


TOOL_REGISTRY: dict[str, ToolSpec] = {}


def tool(description: str, inputs: dict[str, str], output: str):
    """Register a function as an agent tool with documented inputs/outputs."""
    def decorator(func: Callable) -> Callable:
        TOOL_REGISTRY[func.__name__] = ToolSpec(func.__name__, description, inputs, output, func)
        return func
    return decorator


def where_from_filters(filters: dict | None) -> dict | None:
    """Convert {'field': value or [values]} into a Chroma ``where`` clause."""
    conditions = []
    for key, value in (filters or {}).items():
        if value in (None, "", []):
            continue
        conditions.append({key: {"$in": list(value)}} if isinstance(value, (list, tuple, set)) else {key: value})
    if not conditions:
        return None
    return conditions[0] if len(conditions) == 1 else {"$and": conditions}
