"""Language-model providers for the pipeline backend.

* ``openai_compat``: any OpenAI-compatible chat-completions endpoint (OpenAI, OpenRouter, Ollama, LM Studio,
  llama.cpp server, vLLM, ...), with function calling for the callsign lookup when the model supports tools.
* ``anthropic``: the Anthropic Messages API with tool use.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod

from .. import callsign, functions
from ..config import secret
from .base import add_usage
from .http import bearer, post_json

MAX_TOOL_ROUNDS = 3


class LLM(ABC):
    metered = True   # chat() takes ``meter``

    @abstractmethod
    def chat(self, instructions: str, question: str, tools: list | None = None, meter: dict | None = None) -> str:
        """``tools``: extra functions.Tool besides the callsign lookup. ``meter``: filled with {"tools": [names],
        "usage": {token counts}} for the usage meter."""


def _run_extra(tools: list, name: str, arguments, log, heard: str = "") -> dict | None:
    t = functions.find(tools or [], name)
    if t is None:
        return None
    res = functions.call(t, arguments, heard)
    log(f"{name}:", json.dumps(res)[:160])
    return res


class OpenAICompatLLM(LLM):
    def __init__(self, base_url: str, model: str, key: str = "", tools: bool = True, extra_body: dict | None = None,
                 timeout: float = 30.0, callook_url: str = callsign.CALLOOK_URL, log=None):
        self.base_url, self.model, self.key, self.tools = base_url.rstrip("/"), model, key, tools
        self.extra_body, self.timeout, self.callook_url = extra_body or {}, timeout, callook_url
        self.log = log or (lambda *a: None)

    def chat(self, instructions: str, question: str, tools: list | None = None, meter: dict | None = None) -> str:
        meter = meter if meter is not None else {}
        used, usage = meter.setdefault("tools", []), meter.setdefault("usage", {})
        messages: list[dict] = [{"role": "system", "content": instructions}, {"role": "user", "content": question}]
        for _ in range(MAX_TOOL_ROUNDS + 1):
            body = {"model": self.model, "messages": messages, **self.extra_body}
            if self.tools:
                body["tools"] = [callsign.CHAT_TOOL] + [t.chat() for t in tools or []]
            r = post_json(f"{self.base_url}/chat/completions", body, bearer(self.key), self.timeout)
            u = r.get("usage") or {}   # chat completions: prompt_tokens / completion_tokens / total_tokens
            add_usage(usage, u.get("prompt_tokens"), u.get("completion_tokens"), u.get("total_tokens"))
            msg = r["choices"][0]["message"]
            calls = msg.get("tool_calls") or []
            if not calls:
                return (msg.get("content") or "").strip()
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
            for c in calls:
                fn = c.get("function", {})
                used.append(fn.get("name") or "unknown")
                if fn.get("name") == callsign.TOOL_NAME:
                    res = callsign.run_tool(fn.get("arguments"), self.callook_url, question)
                    self.log("callsign lookup:", json.dumps(res)[:160])
                else:
                    res = _run_extra(tools, fn.get("name"), fn.get("arguments"), self.log, question) or {"error": "unknown tool"}
                messages.append({"role": "tool", "tool_call_id": c.get("id"), "content": json.dumps(res)})
        return ""


class AnthropicLLM(LLM):
    """POST /v1/messages. Thinking blocks and tool_use blocks are sent back unchanged in the tool loop."""

    def __init__(self, key: str, model: str, base_url: str = "https://api.anthropic.com", max_tokens: int = 1024,
                 version: str = "2023-06-01", web_search: bool = False, extra_body: dict | None = None,
                 timeout: float = 60.0, callook_url: str = callsign.CALLOOK_URL, log=None):
        self.key, self.model, self.base_url, self.max_tokens = key, model, base_url.rstrip("/"), max_tokens
        self.version, self.web_search, self.extra_body = version, web_search, extra_body or {}
        self.timeout, self.callook_url = timeout, callook_url
        self.log = log or (lambda *a: None)

    def chat(self, instructions: str, question: str, tools: list | None = None, meter: dict | None = None) -> str:
        meter = meter if meter is not None else {}
        used, usage = meter.setdefault("tools", []), meter.setdefault("usage", {})
        extra = list(tools or [])
        messages: list[dict] = [{"role": "user", "content": question}]
        tools = [callsign.ANTHROPIC_TOOL] + [t.anthropic() for t in extra]
        if self.web_search:
            tools.append({"type": "web_search_20260209", "name": "web_search", "max_uses": 2})
        headers = {"x-api-key": self.key, "anthropic-version": self.version}
        for _ in range(MAX_TOOL_ROUNDS + 1):
            body = {"model": self.model, "max_tokens": self.max_tokens, "system": instructions,
                    "messages": messages, "tools": tools, **self.extra_body}
            r = post_json(f"{self.base_url}/v1/messages", body, headers, self.timeout)
            u = r.get("usage") or {}
            add_usage(usage, u.get("input_tokens"), u.get("output_tokens"))
            used.extend(["web_search"] * int((u.get("server_tool_use") or {}).get("web_search_requests") or 0))
            content = r.get("content") or []
            if r.get("stop_reason") == "refusal":
                self.log("the model declined to answer")
                return ""
            if r.get("stop_reason") != "tool_use":
                return " ".join(b.get("text", "") for b in content if b.get("type") == "text").strip()
            messages.append({"role": "assistant", "content": content})
            results = []
            for b in content:
                if b.get("type") != "tool_use":
                    continue
                used.append(b.get("name") or "unknown")
                if b.get("name") == callsign.TOOL_NAME:
                    res = callsign.run_tool(b.get("input") or {}, self.callook_url, question)
                    self.log("callsign lookup:", json.dumps(res)[:160])
                else:
                    res = _run_extra(extra, b.get("name"), b.get("input") or {}, self.log, question) or {"error": "unknown tool"}
                results.append({"type": "tool_result", "tool_use_id": b.get("id"), "content": json.dumps(res)})
            messages.append({"role": "user", "content": results})
        return ""


def make_llm(section: dict, web_search: bool = False, log=None) -> LLM:
    p = section.get("provider", "openai_compat")
    if p == "openai_compat":
        return OpenAICompatLLM(section.get("base_url", "https://api.openai.com/v1"), section["model"],
                               secret(section, "key", required=False), bool(section.get("tools", True)),
                               section.get("extra_body"), float(section.get("timeout", 30)), log=log)
    if p == "anthropic":
        return AnthropicLLM(secret({"key_env": "ANTHROPIC_API_KEY", **section}, "key"), section["model"],
                            section.get("base_url", "https://api.anthropic.com"), int(section.get("max_tokens", 1024)),
                            section.get("version", "2023-06-01"),
                            web_search and bool(section.get("web_search", True)), section.get("extra_body"),
                            float(section.get("timeout", 60)), log=log)
    raise ValueError(f"unknown LLM provider: {p!r}")
