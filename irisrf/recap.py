"""Net recap: "Hey Iris, recap the net": how many checked in, what was talked about, the opinions given.

With ``[recap] enabled``, every transmission's background transcript (tracker.py) is also kept, for ``keep_hours``
only, in recap.jsonl (0600, pruned as it goes): its time, the station that clearly IDed (if any) and the words.
Nothing else is kept, and the file never leaves the node except as a recap. A recap is asked for on the air: the
transmissions of the last hours go to a text model (OpenAI-compatible, default: xAI with the backend key), which
boils them down to check-ins, topics and opinions; the voice model then says it in a few sentences.

Who may ask: ``callers`` (callsigns; empty = anyone). The caller is the station known in the conversation, or the one
that clearly IDs with the request (as memory.py). Opinions are told without callsigns unless ``attribute`` is on.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable

from .functions import Tool
from .memory import own_id

MAX_TEXT = 1500            # characters kept of one transmission
MAX_PROMPT = 60000         # characters of transcript sent for one recap (the newest kept)

RECAP_PROMPT = """You are given speech-to-text transcripts of a ham radio repeater, one transmission per line:
[time] (callsign that IDed, or ?) words. Transcripts have errors: callsigns and words can be misheard.
First find the NET, if there was one: net control opens it ("this is the ... net", "calling the net", a preamble,
"any check-ins"), takes check-ins (a roll call), and closes it ("the net is secured / closed", "closing the net").
If there was more than one, use the latest. Recap ONLY the net, from its opening to its close (or the last line),
and ignore the ordinary talk before and after it.
NET: its name and when it ran (start and end time).
CHECK-INS: how many stations checked in, counted from the roll call / net control's acknowledgements{calls_line}.
TOPICS: the main subjects talked about in the net, a few words each, most talked about first (at most 6).
OPINIONS: the views people gave on those subjects: agreements, disagreements, recommendations{who_line}.
If there was no net, start with "NO NET:" and recap the ordinary talk the same way (stations heard instead of
check-ins).
Leave out: repeater IDs and courtesy tones, personal matters (health, family, money, addresses, phone numbers,
when people are away from home), and anything embarrassing. Don't invent anything that isn't in the transcripts.
If it's only IDs and noise, say there was no real conversation. Plain text, under 170 words."""

DESCRIPTION = ("Recap what was talked about on this repeater in the last hours (\"recap the net\", \"what did they "
               "talk about tonight?\", \"how many checked in?\"): how many stations checked in, the topics, and the "
               "opinions people gave.")
PARAMETERS = {"type": "object", "properties": {
    "hours": {"type": "number", "description": "how far back, in hours: 'the net' or 'tonight' = 12 (the latest net "
                                               "in that time is found), 'the last hour' = 1; 12 if they don't say"}}, "required": []}


class Recap:
    def __init__(self, path: str, llm=None, keep_hours: float = 24, callers: list[str] | None = None,
                 attribute: bool = False, speaker: Callable[[str], str | None] | None = None,
                 checkins: Callable[[float], list[str]] | None = None, log: Callable[..., None] | None = None):
        """``speaker(heard)``: the caller's callsign; ``checkins(since)``: the callsigns that IDed since then
        (the tracker's, already checked against the license data)."""
        self.path, self.llm, self.keep_s = path, llm, float(keep_hours) * 3600
        self.callers = {c.upper() for c in (callers or [])}
        self.attribute = attribute
        self.speaker = speaker or own_id
        self.checkins = checkins
        self.log = log or (lambda *a: None)
        self._lock = threading.Lock()
        self._pruned = 0.0

    # ---------------------------------------------------------------- storage
    def hear(self, text: str, now: float | None = None) -> None:
        words = " ".join((text or "").split())
        if not words:
            return
        now = time.time() if now is None else now
        rec = {"t": round(now, 1), "call": own_id(words), "text": words[:MAX_TEXT]}
        with self._lock:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a") as f:
                f.write(json.dumps(rec) + "\n")
            if now - self._pruned > 3600:
                self._prune(now)

    def _load(self) -> list[dict]:
        try:
            with open(self.path) as f:
                return [json.loads(x) for x in f if x.strip()]
        except FileNotFoundError:
            return []
        except ValueError:
            return []

    def _prune(self, now: float) -> None:
        """Drop what's older than keep_hours (under the lock)."""
        self._pruned = now
        recs = [r for r in self._load() if now - r.get("t", 0) <= self.keep_s]
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in recs)
        os.replace(tmp, self.path)

    def since(self, t0: float) -> list[dict]:
        with self._lock:
            return [r for r in self._load() if r.get("t", 0) >= t0]

    # ---------------------------------------------------------------- the tool
    def recap(self, heard: str, hours: float | None = None, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        if self.callers:
            call = self.speaker(heard or "")
            if not call:
                return {"error": "Recaps are only for certain stations. Ask them to say their callsign with the request."}
            if call.upper() not in self.callers:
                self.log(f"recap refused for {call}")
                return {"refused": True, "note": "Say briefly that net recaps aren't available to them."}
        try:
            hours = float(hours) if hours else 12.0
        except (TypeError, ValueError):
            hours = 12.0
        hours = max(0.25, min(hours, self.keep_s / 3600))
        t0 = now - hours * 3600
        recs = [r for r in self.since(t0) if len(r.get("text", "").split()) >= 3]
        calls = self.checkins(t0) if self.checkins else sorted({r["call"] for r in recs if r.get("call")})
        out: dict = {"hours": hours, "transmissions": len(recs), "stations_ided": len(calls)}
        if not recs:
            out["note"] = "Nothing was said on the repeater in that time (or nothing was kept): say so."
            return out
        if self.llm is None:
            out["note"] = "There's no text model for recaps on this node: give only the counts."
            return out
        lines = [f"[{time.strftime('%H:%M', time.localtime(r['t']))}] ({r.get('call') or '?'}) {r['text']}" for r in recs]
        body = "\n".join(lines)[-MAX_PROMPT:]
        prompt = RECAP_PROMPT.format(
            calls_line=(", and their callsigns" if self.attribute else ", a number only, no callsigns"),
            who_line=(", with the callsign of who said it" if self.attribute else ", without saying who said what "
                      "(\"most liked\", \"one station disagreed\")"))
        try:
            text = " ".join(str(self.llm.chat(prompt, f"Stations that IDed: {len(calls)}"
                                              + (f" ({', '.join(calls)})" if self.attribute else "")
                                              + f"\n\n{body}") or "").split())
        except Exception as e:     # noqa: BLE001 - a recap is never worth an error on the air
            self.log(f"recap failed: {e}")
            out["note"] = "The recap couldn't be made just now: give only the counts and say to try again later."
            return out
        self.log(f"recap of {hours:g} h: {len(recs)} transmissions, {len(calls)} stations")
        out["recap"] = text
        out["how_to_answer"] = ("Say it in three or four short spoken sentences: which net and how many checked in, "
                                "the main topics, the opinions. If the recap starts with NO NET, say there was no net, "
                                "then what people talked about. Don't read lists or exact times."
                                + ("" if self.attribute else " Don't name any callsigns or who said what."))
        return out

    def tool(self) -> Tool:
        return Tool("net_recap", DESCRIPTION, PARAMETERS,
                    lambda args, heard="": self.recap(heard, args.get("hours")), with_heard=True)
