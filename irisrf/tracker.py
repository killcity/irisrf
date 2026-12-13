"""Callsigns heard on the frequency (private web page only) and the transcript rescue.

Every received transmission (after the wake check) is transcribed in the background. The text is used for two
things and then thrown away:
* callsigns: which ones were heard and which one IDed (the speaker: "this is ...", "de ...", or the last call in the
  transmission). Kept per transmission in calls.jsonl: time, length, callsigns. Never given to the AI, never said
  on the air.
* the transcript rescue: ``on_text`` is called with the text; the engine answers the transmission if the text has
  the assistant's name but the wake model missed it. It runs on its own thread so a long answer never holds up
  the transcription of later transmissions.
Several workers (default 3) so a long transmission or a slow request doesn't hold up the rest.
"""

from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
from collections.abc import Callable

from .backends.base import Transcriber

PHON = {"alpha": "A", "alfa": "A", "bravo": "B", "charlie": "C", "delta": "D", "echo": "E", "foxtrot": "F", "fox": "F",
        "golf": "G", "hotel": "H", "india": "I", "juliet": "J", "juliett": "J", "kilo": "K", "lima": "L", "mike": "M",
        "november": "N", "oscar": "O", "papa": "P", "quebec": "Q", "romeo": "R", "sierra": "S", "tango": "T",
        "uniform": "U", "victor": "V", "whiskey": "W", "whisky": "W", "xray": "X", "x-ray": "X", "yankee": "Y",
        "zulu": "Z"}
NUM = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
       "eight": "8", "nine": "9", "niner": "9"}
CALL = re.compile(r"^(?:[KNW][A-Z]?|A[A-L])\d[A-Z]{1,3}$")   # US amateur callsign


def find_calls(text: str) -> tuple[list[tuple[str, int]], list[str]]:
    """([(callsign, token position)] in the order heard, tokens): "W1ABC", "W 1 A B C", "whiskey one alpha ..."."""
    toks = re.findall(r"[A-Za-z0-9-]+", text.replace("x ray", "xray").replace("X-ray", "xray"))
    chars: list[tuple[str | None, int]] = []
    for i, w in enumerate(toks):
        lw = w.lower()
        if lw in PHON:
            chars.append((PHON[lw], i))
        elif lw in NUM:
            chars.append((NUM[lw], i))
        elif re.fullmatch(r"[B-HJ-Zb-hj-z]|\d", w):
            chars.append((w.upper(), i))   # single letters; "I" and "A" are words far more often than letters
        elif re.fullmatch(r"[A-Za-z]{1,2}\d[A-Za-z]{1,3}", w):
            chars.append((w.upper(), i))   # already written as a callsign
        else:
            chars.append((None, i))
    out: list[tuple[str, int]] = []
    run: list[tuple[str, int]] = []
    for c, i in chars + [(None, -1)]:
        if c is None:
            s = "".join(x for x, _ in run)
            for n in range(min(len(s), 6), 3, -1):     # the longest valid callsign in the run
                for st in range(0, len(s) - n + 1):
                    if CALL.match(s[st:st + n]):
                        out.append((s[st:st + n], run[0][1]))
                        s = ""
                        break
                if not s:
                    break
            run = []
        else:
            run.append((c, i))
    return out, toks


def speaker(text: str) -> tuple[str | None, list[str]]:
    calls, toks = find_calls(text)
    if not calls:
        return None, []
    low = [t.lower() for t in toks]
    for c, pos in calls:
        before = " ".join(low[max(0, pos - 2):pos])
        if before.endswith("this is") or before.endswith("de") or before.endswith("is"):
            return c, [x for x, _ in calls]
    return calls[-1][0], [x for x, _ in calls]


class Tracker:
    def __init__(self, stt: Transcriber | None, path: str, log: Callable[..., None],
                 on_text: Callable[[str, str, bytes], None] | None = None, workers: int = 3, min_s: float = 1.5):
        self.stt, self.path, self.log, self.on_text, self.min_s = stt, path, log, on_text, min_s
        self.q: queue.Queue = queue.Queue(maxsize=200)
        self.recs: list[dict] = []
        self.lock = threading.Lock()
        if os.path.exists(path):
            with open(path) as f:
                for line in f.readlines()[-20000:]:
                    try:
                        self.recs.append(json.loads(line))
                    except ValueError:
                        pass
        if stt is not None:
            for _ in range(max(1, workers)):
                threading.Thread(target=self._run, daemon=True, name="tracker").start()

    def add(self, rid: str, t: float, secs: float, wav: bytes) -> None:
        if self.stt is None or secs < self.min_s:
            return
        try:
            self.q.put_nowait((rid, t, secs, wav))
        except queue.Full:
            pass

    def _run(self) -> None:
        while True:
            rid, t, secs, wav = self.q.get()
            try:
                text = self.stt.transcribe(wav)
                if self.on_text:
                    threading.Thread(target=self._hook, args=(rid, text, wav), daemon=True).start()
                spk, calls = speaker(text)
                del text                                      # the words are not kept
                r = {"id": rid, "t": t, "secs": secs, "speaker": spk, "calls": sorted(set(calls))}
                with self.lock:
                    self.recs.append(r)
                    del self.recs[:-20000]
                    with open(self.path, "a") as f:
                        f.write(json.dumps(r) + "\n")
            except Exception as e:
                self.log("callsign check failed:", repr(e)[:120])

    def _hook(self, rid: str, text: str, wav: bytes) -> None:
        try:
            self.on_text(rid, text, wav)
        except Exception as e:
            self.log("transcript hook failed:", repr(e)[:120])

    def summary(self, since: float) -> dict:
        with self.lock:
            rs = [r for r in self.recs if r["t"] >= since]
        by: dict[str, dict] = {}
        for r in rs:
            if r["speaker"]:
                d = by.setdefault(r["speaker"], {"call": r["speaker"], "tx": 0, "secs": 0.0, "last": 0})
                d["tx"] += 1
                d["secs"] += r["secs"]
                d["last"] = max(d["last"], r["t"])
            for c in r["calls"]:
                if c != r["speaker"]:
                    by.setdefault(c, {"call": c, "tx": 0, "secs": 0.0, "last": r["t"]})
                    by[c]["last"] = max(by[c]["last"], r["t"])
        top = sorted(by.values(), key=lambda d: (-d["secs"], -d["tx"]))[:25]
        for d in top:
            d["min"] = round(d.pop("secs") / 60, 1)
            d["last"] = time.strftime("%H:%M", time.localtime(d["last"]))
        return {"calls": top, "checked": len(rs), "with_id": sum(1 for r in rs if r["speaker"])}
