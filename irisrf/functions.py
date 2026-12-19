"""Function tools the assistant can call, in one place, with the three wire formats the backends need.

The callsign lookup (callsign.py) is built into every backend; extra tools (e.g. repeater_stats, stats.py) are
added by the engine to ``Backend.extra_tools``.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    run: Callable[..., Any]
    with_heard: bool = False   # run(args, heard): it needs the transcript (whose notes, memory.py)

    def realtime(self) -> dict:     # OpenAI Realtime / xAI voice agent
        return {"type": "function", "name": self.name, "description": self.description, "parameters": self.parameters}

    def chat(self) -> dict:         # OpenAI-compatible chat completions
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                 "parameters": self.parameters}}

    def anthropic(self) -> dict:    # Anthropic Messages API
        return {"name": self.name, "description": self.description, "input_schema": self.parameters}


def find(tools: list[Tool], name: str | None) -> Tool | None:
    return next((t for t in tools if t.name == name), None)


def call(tool: Tool, arguments: str | dict | None, heard: str = "") -> Any:
    """Run a tool from a model's call (JSON string or dict); errors come back as a result, never raised."""
    try:
        args = json.loads(arguments or "{}") if isinstance(arguments, str) else dict(arguments or {})
        return tool.run(args, heard or "") if tool.with_heard else tool.run(args)
    except Exception as e:
        return {"error": f"{tool.name} failed: {e}"[:120]}
