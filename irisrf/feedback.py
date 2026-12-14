"""Requests and problem reports from people on the air: "Hey Iris, make a note: you cut me off earlier."

The assistant calls the ``note_feedback`` tool with the request in the person's words (and their callsign if they
said it); it's kept in ``data/feedback.jsonl`` with the time and the transmission it came from, and listed on the
web page's Requests tab, where an admin marks it done or deletes it. At most ``max_per_day`` notes a day and 500
characters each, so nobody can flood it.
"""

from __future__ import annotations

import json
import os
import secrets
import threading
import time
from collections.abc import Callable

from .functions import Tool

DESCRIPTION = ("Save a request, suggestion or problem report about you (the assistant) for the station's operators: "
               "a feature someone wants, something that didn't work, a wrong answer, a complaint about how you behave. "
               "Use it when someone asks you to note, report or pass on something like that.")
PARAMETERS = {"type": "object", "properties": {
    "text": {"type": "string", "description": "The request or problem, in the person's own words, one or two sentences"},
    "callsign": {"type": "string", "description": "Their callsign, if they said it; otherwise empty"}},
    "required": ["text"]}
MAX_TEXT = 500


class FeedbackBox:
    def __init__(self, path: str, max_per_day: int = 20, current: Callable[[], str | None] | None = None,
                 log: Callable[..., None] | None = None):
        self.path, self.max_per_day = path, max_per_day
        self.current = current or (lambda: None)
        self.log = log or (lambda *a: None)
        self._lock = threading.Lock()

    def _load(self) -> list[dict]:
        try:
            with open(self.path) as f:
                return [json.loads(line) for line in f if line.strip()]
        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict]) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            f.writelines(json.dumps(i) + "\n" for i in items)
        os.replace(tmp, self.path)

    def add(self, text: str, callsign: str = "", now: float | None = None) -> dict:
        now = time.time() if now is None else now
        text = " ".join(str(text or "").split())[:MAX_TEXT]
        if not text:
            return {"error": "nothing to note"}
        with self._lock:
            items = self._load()
            if sum(1 for i in items if now - i["t"] < 86400) >= self.max_per_day:
                return {"error": "the request list is full for today; ask them to try again tomorrow"}
            item = {"id": secrets.token_hex(4), "t": now, "time": time.strftime("%Y-%m-%d %H:%M", time.localtime(now)),
                    "text": text, "callsign": " ".join(str(callsign or "").upper().split())[:12],
                    "transmission": self.current(), "status": "open"}
            with open(self.path, "a") as f:
                f.write(json.dumps(item) + "\n")
        self.log(f"request noted{' from ' + item['callsign'] if item['callsign'] else ''}: {text[:100]}")
        return {"saved": True, "note": "Confirm in one short sentence that you passed it on; don't promise a fix or a date."}

    def listing(self) -> list[dict]:
        return sorted(self._load(), key=lambda i: -i["t"])

    def update(self, item_id: str, status: str | None = None, delete: bool = False) -> bool:
        with self._lock:
            items = self._load()
            hit = [i for i in items if i["id"] == item_id]
            if not hit:
                return False
            if delete:
                items = [i for i in items if i["id"] != item_id]
            elif status in ("open", "done"):
                hit[0]["status"] = status
            self._save(items)
            return True

    def tool(self) -> Tool:
        return Tool("note_feedback", DESCRIPTION, PARAMETERS,
                    lambda args: self.add(args.get("text", ""), args.get("callsign", "")))
