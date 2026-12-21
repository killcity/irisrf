"""Callsigns heard on the frequency (private web page only) and the transcript rescue.

Every received transmission (after the wake check) is transcribed in the background. The text is used for these
things and then thrown away (with ``[recap] enabled`` it is also kept for ``keep_hours`` in recap.jsonl; with ``[memory] learn`` on, memory.py also gets it: clearly IDed talk goes to a text
model for a short personality sketch of that operator, and the words are dropped once the sketch is updated):
* callsigns: which ones were heard and which one IDed (the speaker: "this is ...", "de ...", or the last call in the
  transmission). Kept per transmission in calls.jsonl: time, length, callsigns. Never given to the AI, never said
  on the air.
* callsign check (``Verifier``): speech-to-text mishears a letter now and then ("Kilo Zulu" for "Kilo Charlie").
  Each new call is looked up once in the FCC license data (callook.info, the same service as the lookup tool); a
  call that doesn't exist is merged into a licensed call heard in the last 30 days that is one character off
  (changed, added or missing), or dropped. Calls that can't be checked (no network) are kept as heard.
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
            where = [t for x, t in run for _ in x]      # the token each character came from
            out.extend(_calls_in(s, where))
            run = []
        else:
            run.append((c, i))
    return out, toks


def _calls_in(s: str, where: list[int]) -> list[tuple[str, int]]:
    """Every callsign in a run of letters and digits, in order: the longest first, then the rest on either side of it
    ("W1ROM, KC1NZD" spoken back to back is one run; 12-19 it gave only the second)."""
    for n in range(min(len(s), 6), 3, -1):
        for st in range(0, len(s) - n + 1):
            if CALL.match(s[st:st + n]):
                return (_calls_in(s[:st], where[:st]) + [(s[st:st + n], where[st])]
                        + _calls_in(s[st + n:], where[st + n:]))
    return []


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


SOUND_ALIKE = ("BCDEGPTVZ", "MN", "FSX", "AJK", "IY", "QU")   # letters that sound alike on the air ("bee"/"pee")


def sound_alikes(call: str) -> list[str]:
    """Valid callsigns one sound-alike letter away ("KP1EZW" -> "KB1EZW", "KC1EZW", ...)."""
    out = []
    for i, ch in enumerate(call):
        for grp in SOUND_ALIKE:
            if ch in grp:
                out += [a for a in (call[:i] + x + call[i + 1:] for x in grp if x != ch) if CALL.match(a)]
    return list(dict.fromkeys(out))


def _one_off(a: str, b: str) -> bool:
    """One character different, added or missing ("KZ1NZD" / "KC1NZD", "WX1DW" / "WX1D")."""
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b, strict=True)) == 1
    if abs(len(a) - len(b)) != 1:
        return False
    long, short = (a, b) if len(a) > len(b) else (b, a)
    return any(long[:i] + long[i + 1:] == short for i in range(len(long)))


class Verifier:
    """Which callsigns are licensed (FCC data via callook.info), cached on disk: valid ones for 30 days, others 7."""

    def __init__(self, path: str, lookup: Callable[[str], bool | None] | None = None, log: Callable[..., None] = print):
        self.path, self.log = path, log
        self.lookup = lookup or self._callook
        self.lock = threading.Lock()
        self.cache: dict[str, dict] = {}
        try:
            with open(path) as f:
                self.cache = json.load(f)
        except (OSError, ValueError):
            pass

    @staticmethod
    def _callook(call: str) -> bool | None:
        from .callsign import lookup_callsign
        try:
            return bool(lookup_callsign(call).get("found"))
        except Exception:
            return None   # network trouble: unknown, the call is kept as heard

    def known(self, call: str) -> bool | None:
        """The cached verdict, no network: True, False or None (not checked yet, or too old)."""
        with self.lock:
            v = self.cache.get(call)
        if v and time.time() - v["t"] < (30 if v["ok"] else 7) * 86400:
            return v["ok"]
        return None

    def check(self, call: str) -> bool | None:
        v = self.known(call)
        if v is not None:
            return v
        v = self.lookup(call)
        if v is not None:
            with self.lock:
                self.cache[call] = {"ok": v, "t": round(time.time())}
                tmp = self.path + ".tmp"
                with open(tmp, "w") as f:
                    json.dump(self.cache, f)
                os.replace(tmp, self.path)
        return v

    def fix(self, call: str, licensed: set[str], network: bool = True) -> str | None:
        """The call as it should be counted: itself if licensed (or not checkable), the one licensed call heard
        recently that it's one character off from, or None (no such call: dropped)."""
        ok = self.check(call) if network else self.known(call)
        if ok is not False:
            return call
        near = [c for c in licensed if _one_off(call, c)]
        return near[0] if len(near) == 1 else None


class Tracker:
    def __init__(self, stt: Transcriber | None, path: str, log: Callable[..., None],
                 on_text: Callable[[str, str, bytes], None] | None = None, workers: int = 3, min_s: float = 1.5,
                 verifier: Verifier | None = None):
        self.stt, self.path, self.log, self.on_text, self.min_s = stt, path, log, on_text, min_s
        self.verifier = verifier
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
            if verifier is not None:
                threading.Thread(target=self._check_history, daemon=True, name="callcheck").start()

    def licensed(self, since_days: float = 30) -> set[str]:
        return self._licensed(since_days)

    def _licensed(self, since_days: float = 30) -> set[str]:
        """Calls heard in the last 30 days that the license data has confirmed (cache only, no network)."""
        since = time.time() - since_days * 86400
        with self.lock:
            calls = {c for r in self.recs if r["t"] >= since for c in r["calls"]}
        return {c for c in calls if self.verifier and self.verifier.known(c) is True}

    def _fix(self, spk: str | None, calls: list[str], network: bool = True) -> tuple[str | None, list[str]]:
        if self.verifier is None:
            return spk, calls
        lic = self._licensed()
        fixed = {c: self.verifier.fix(c, lic, network) for c in set(calls) | ({spk} if spk else set())}
        return (fixed.get(spk) if spk else None), sorted({fixed[c] for c in calls if fixed[c]})

    def _check_history(self) -> None:
        """Once at start: check the calls already in the history (one lookup a second, at most 500), valid first so
        misheard ones can be merged into them."""
        since = time.time() - 30 * 86400
        with self.lock:
            calls = sorted({c for r in self.recs if r["t"] >= since for c in r["calls"]})
        n = 0
        for c in calls:
            if self.verifier.known(c) is None and n < 500:
                self.verifier.check(c)
                n += 1
                time.sleep(1.0)
        if n:
            self.log(f"checked {n} callsigns heard before against the license data")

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
                from .memory import own_id
                ided = spk is not None and own_id(text) == spk   # it clearly IDed (not only mentioned): "last on"
                del text                                      # the words are not kept
                heard = sorted(set(calls))
                spk, calls = self._fix(spk, heard)
                r = {"id": rid, "t": t, "secs": secs, "speaker": spk, "calls": calls, "ided": ided}
                if calls != heard:
                    r["heard_as"] = heard                     # what speech-to-text made of them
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

    def summary(self, since: float, call: str | None = None) -> dict:
        with self.lock:
            rs = [r for r in self.recs if r["t"] >= since]
        if self.verifier is not None:   # older records were saved before the check: fix them from the cache
            lic = self._licensed()
            out = []
            for r in rs:
                spk = self.verifier.fix(r["speaker"], lic, network=False) if r["speaker"] else None
                calls = sorted({f for f in (self.verifier.fix(c, lic, network=False) for c in r["calls"]) if f})
                out.append({**r, "speaker": spk, "calls": calls})
            rs = out
        by: dict[str, dict] = {}
        for r in rs:
            if r["speaker"]:
                d = by.setdefault(r["speaker"], {"call": r["speaker"], "tx": 0, "secs": 0.0, "last": 0})
                d["tx"] += 1
                d["secs"] += r["secs"]
                d["last"] = max(d["last"], r["t"])
                if r.get("ided", True):        # older records didn't say: taken as before
                    d["last_id_t"] = max(d.get("last_id_t", 0), r["t"])   # last time it clearly IDed itself
            for c in r["calls"]:
                if c != r["speaker"]:
                    by.setdefault(c, {"call": c, "tx": 0, "secs": 0.0, "last": r["t"]})
                    by[c]["last"] = max(by[c]["last"], r["t"])
        if call:
            d = by.get(call.upper())
            return {"call": call.upper(), "last_on_air": d.get("last_id_t") if d else None,
                    "last_mentioned": d["last"] if d else None, "checked": len(rs)}
        top = sorted(by.values(), key=lambda d: (-d["secs"], -d["tx"]))[:25]
        for d in top:
            d["min"] = round(d.pop("secs") / 60, 1)
            d["last"] = time.strftime("%H:%M", time.localtime(d["last"]))
            d.pop("last_id_t", None)
        return {"calls": top, "checked": len(rs), "with_id": sum(1 for r in rs if r["speaker"])}
