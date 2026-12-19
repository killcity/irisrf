"""Things people ask the assistant to remember about themselves: "Hey Iris, remember I shoot muzzleloaders."

Opt-in only. A note is kept under a callsign only when that person asks, and only for the callsign spoken in the
same transmission (or already given earlier in the conversation), so nobody can file notes under someone else's call
by naming it in passing: "remember that W1ABC hates the AI" is not about the speaker. With several callsigns in a
transmission and none known from the conversation, nothing is saved and the assistant asks for theirs alone.

Personality sketches (``[memory] learn``): from transmissions on the frequency where a station IDs itself clearly
("this is W1ABC", or its own call closing the transmission, not "back to you, W1ABC"), a few at a time, a text model
keeps a short sketch of that operator: temperament, humor, interests, how they talk. Not a record of what they said:
no specific conversations, plans, schedules, places beyond their town, and nothing about health, family troubles,
money, politics or religion. The transcripts are dropped once the sketch is updated.

When someone talks to the assistant in a conversation, their notes and sketch go into its instructions so it can be
personal ("any rounds through that .45 lately?"). Nobody else's ever do. "What do you know about me?" reads them back,
"forget me" deletes both and stops the sketching for that callsign, and the web page lists everything for the
station's admins to delete.

Kept in ``data/memory.json`` (mode 0600): {"W1ABC": {"notes": [{"t", "time", "text"}], "profile": "...",
"profile_t": ..., "opt_out": false}}. At most MAX_NOTES notes per callsign (the oldest go), MAX_TEXT characters
each, MAX_PER_DAY new notes a day in all, and MAX_LEARN_PER_DAY sketch updates a day.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Callable

from . import safety
from .functions import Tool
from .tracker import NUM, PHON, find_calls

MAX_NOTES = 12
MAX_TEXT = 200
MAX_PER_DAY = 40
MAX_LEARN_PER_DAY = 60
MAX_PROFILE = 500
LEARN_MIN_WORDS = 12          # shorter transmissions ("roger, 73") say nothing about anyone
LEARN_BATCH_CHARS = 1500      # a sketch update once this much of someone's talk has been heard...
LEARN_GAP_S = 3600            # ...and at most once an hour per person
HANDOFF = re.compile(r"(?:back to|over to|to you|go ahead|roger|thanks|thank you|hey|hi|hello|morning|evening|"
                     r"good to hear you|say hi to|tell)\W*$", re.I)

PROFILE_PROMPT = """You keep short personality sketches of amateur radio operators who talk on a local repeater, so
the repeater's friendly AI assistant can be a little more personal with them when they talk to it.

You get the current sketch of one operator (maybe none) and a few new things they said on the air. Write the updated
sketch: at most 4 short lines, under 400 characters. Describe the person, not the conversations:
- temperament and humor (dry, upbeat, grumbly, a storyteller, a joker...), how they talk
- lasting interests and hobbies (radios, boats, muzzleloaders...), their town if they say it
- whether they seem to enjoy ribbing, and how they feel about the AI assistant, if it shows
Never include: what they did or plan to do on a given day, quotes, schedules or when they're away from home, other
people's names, health, family matters, money, politics, religion, or anything embarrassing. If the new talk adds
nothing, return the current sketch unchanged. Return only the sketch text."""

REMEMBER = Tool(
    "remember_about_me",
    "Save something a person asked you to remember about THEMSELVES (\"remember I'm on Sebago Lake\", \"remember I "
    "collect muzzleloaders\"), so you can be personal with them next time. Only facts about the speaker, in a few "
    "words, and only when they ask you to remember. Never notes about anyone else.",
    {"type": "object", "properties": {
        "fact": {"type": "string", "description": "What to remember about them, a few words, e.g. \"shoots a .45 caplock\""}},
     "required": ["fact"]},
    lambda args: None)
RECALL = Tool(
    "what_you_remember_about_me",
    "Read back what the speaker asked you to remember about themselves (\"what do you know about me?\").",
    {"type": "object", "properties": {}}, lambda args: None)
FORGET = Tool(
    "forget_me",
    "Delete everything the speaker asked you to remember about them (\"forget me\", \"forget what I told you\").",
    {"type": "object", "properties": {}}, lambda args: None)

NO_CALL = {"error": "I need their callsign to remember things for them. Ask them to say just their own callsign "
                    "with the request."}


class Memory:
    def __init__(self, path: str, conv_call: Callable[[], str | None] | None = None,
                 log: Callable[..., None] | None = None, llm=None, names: dict[str, str] | None = None):
        """``llm``: a text model with chat(instructions, question) for the sketches (None: no sketches).
        ``names``: callsign -> first name, from the station's own config ("W1ABC" = "Dana")."""
        self.path = path
        self.conv_call = conv_call or (lambda: None)
        self.log = log or (lambda *a: None)
        self.llm = llm
        self.names = {k.upper(): str(v).strip() for k, v in (names or {}).items() if str(v).strip()}
        self._lock = threading.Lock()
        self._heard: dict[str, list[str]] = {}     # transcripts waiting for a sketch update (never written to disk)
        self._learning = False
        self._learned: list[float] = []

    # ---------------------------------------------------------------- storage
    def _load(self) -> dict[str, dict]:
        try:
            with open(self.path) as f:
                d = json.load(f)
        except (OSError, ValueError):
            return {}
        out = {}
        for k, v in d.items():
            if isinstance(v, list):          # 0.1.39 before sketches: just the notes
                v = {"notes": v}
            if isinstance(v, dict):
                out[k] = v
        return out

    def _save(self, d: dict) -> None:
        d = {k: v for k, v in d.items() if v.get("notes") or v.get("profile") or v.get("opt_out")}
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(d, f, indent=1)
        os.replace(tmp, self.path)

    def notes(self, call: str | None) -> list[str]:
        if not call:
            return []
        with self._lock:
            return [n["text"] for n in self._load().get(call.upper(), {}).get("notes", [])]

    def profile(self, call: str | None) -> str:
        if not call:
            return ""
        with self._lock:
            return str(self._load().get(call.upper(), {}).get("profile", ""))

    def name(self, call: str | None) -> str:
        return self.names.get((call or "").upper(), "")

    def listing(self) -> list[dict]:
        with self._lock:
            d = self._load()
        calls = sorted(set(d) | set(self.names))
        return [{"call": c, "name": self.names.get(c, ""), "notes": d.get(c, {}).get("notes", []),
                 "profile": d.get(c, {}).get("profile", ""), "opt_out": bool(d.get(c, {}).get("opt_out"))}
                for c in calls]

    def delete(self, call: str, index: int | None = None, what: str = "all") -> bool:
        """Delete a callsign's notes and sketch ("all"), its sketch ("profile"), or one note (``index``)."""
        call = call.upper()
        with self._lock:
            d = self._load()
            e = d.get(call)
            if e is None:
                return False
            if index is not None:
                ns = e.get("notes", [])
                if not 0 <= index < len(ns):
                    return False
                del ns[index]
            elif what == "profile":
                e.pop("profile", None)
                e.pop("profile_t", None)
            else:
                e.pop("notes", None)
                e.pop("profile", None)
                e.pop("profile_t", None)
            self._save(d)
        self._heard.pop(call, None)
        return True

    def opt_out(self, call: str) -> bool:
        """"Forget me": notes and sketch gone, and no more sketching of that callsign (until they ask to be remembered)."""
        call = call.upper()
        with self._lock:
            d = self._load()
            had = bool(d.get(call, {}).get("notes") or d.get(call, {}).get("profile"))
            d[call] = {"opt_out": True}
            self._save(d)
        self._heard.pop(call, None)
        return had

    # ---------------------------------------------------------------- who is speaking
    def speaker(self, heard: str) -> str | None:
        """The speaker's callsign: the one already given in the conversation (said again here, or not said at all),
        else the station that clearly IDed in this transmission (own_id). A call that's only mentioned is somebody
        else's: nobody (no name, no notes) rather than a guess."""
        calls = list(dict.fromkeys(c for c, _ in find_calls(heard or "")[0]))
        known = self.conv_call()
        if known and (not calls or known in calls):
            return known
        return own_id(heard or "")    # a call only mentioned ("when was W1ABC on?") isn't who's talking

    # ---------------------------------------------------------------- personality sketches (overheard)
    def hear(self, text: str, now: float | None = None) -> None:
        """A transmission's background transcript. Kept (in memory only) under the station that clearly IDed in it,
        until there's enough for a sketch update (on its own thread)."""
        if self.llm is None:
            return
        now = time.time() if now is None else now
        call = own_id(text or "")
        if not call or len((text or "").split()) < LEARN_MIN_WORDS:
            return
        with self._lock:
            entry = self._load().get(call) or {}
            if entry.get("opt_out"):
                return
            buf = self._heard.setdefault(call, [])
            buf.append(" ".join(text.split())[:LEARN_BATCH_CHARS])
            if (sum(len(b) for b in buf) < LEARN_BATCH_CHARS or now - entry.get("profile_t", 0) < LEARN_GAP_S
                    or self._learning or len([t for t in self._learned if now - t < 86400]) >= MAX_LEARN_PER_DAY):
                del buf[:-12]
                return
            texts = self._heard.pop(call)
            self._learning = True
            self._learned = [t for t in self._learned if now - t < 86400] + [now]
            old = entry.get("profile", "")
        threading.Thread(target=self._sketch, args=(call, old, texts, now), daemon=True).start()

    def _sketch(self, call: str, old: str, texts: list[str], now: float) -> None:
        try:
            q = (f"Current sketch of {call}: {old or '(none yet)'}\n\nNew things {call} said on the air:\n"
                 + "\n".join(f"- {t}" for t in texts))
            new = " ".join(str(self.llm.chat(PROFILE_PROMPT, q) or "").split())[:MAX_PROFILE]
            if not new or safety.BAD.search(new):
                self.log(f"sketch for {call}: nothing usable")
                return
            with self._lock:
                d = self._load()
                e = d.setdefault(call, {})
                if e.get("opt_out"):
                    return
                e.update(profile=new, profile_t=now)
                self._save(d)
            self.log(f"sketch updated for {call}: {new[:160]}")
        except Exception as e:
            self.log(f"sketch for {call} failed:", repr(e)[:120])
        finally:
            self._learning = False

    # ---------------------------------------------------------------- the tools
    def remember(self, fact: str, heard: str, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        call = self.speaker(heard)
        if not call:
            return NO_CALL
        fact = " ".join(str(fact or "").split())[:MAX_TEXT]
        if not fact:
            return {"error": "nothing to remember"}
        if safety.BAD.search(fact) or re.search(r"https?://|www\.|\d{3}\D?\d{3}\D?\d{4}", fact):
            return {"error": "That can't be saved. Say you can only remember friendly, simple facts."}
        with self._lock:
            d = self._load()
            today = sum(1 for e in d.values() for n in e.get("notes", []) if now - n.get("t", 0) < 86400)
            if today >= MAX_PER_DAY:
                return {"error": "Your memory is full for today; ask them to try again tomorrow."}
            e = d.setdefault(call, {})
            ns = [n for n in e.get("notes", []) if n["text"].lower() != fact.lower()]
            ns.append({"t": now, "time": time.strftime("%Y-%m-%d %H:%M", time.localtime(now)), "text": fact})
            e["notes"] = ns[-MAX_NOTES:]
            e.pop("opt_out", None)            # asking to be remembered undoes "forget me"
            self._save(d)
        self.log(f"remembered for {call}: {fact[:100]}")
        return {"saved": True, "callsign": call,
                "note": "Confirm in a few friendly words. Don't say their callsign."}

    def recall(self, heard: str) -> dict:
        call = self.speaker(heard)
        if not call:
            return NO_CALL
        ns, prof = self.notes(call), self.profile(call)
        self.log(f"read back {len(ns)} note(s){' and the sketch' if prof else ''} for {call}")
        return {"callsign": call, "name": self.name(call), "they_asked_you_to_remember": ns,
                "your_impression_of_them": prof,
                "note": "Tell them honestly in two or three sentences, with good humor: what they asked you to remember, "
                        "and your impression of them from the air. If there's nothing, say so. Mention they can say "
                        "'forget me' any time."}

    def forget(self, heard: str) -> dict:
        call = self.speaker(heard)
        if not call:
            return NO_CALL
        had = self.opt_out(call)
        self.log(f"forgot {call}, no more sketching" if had else f"{call} opted out (nothing kept)")
        return {"forgotten": had, "note": "Confirm briefly that you've forgotten what they told you."}

    def tools(self) -> list[Tool]:
        return [Tool(REMEMBER.name, REMEMBER.description, REMEMBER.parameters,
                     lambda args, heard="": self.remember(args.get("fact", ""), heard), with_heard=True),
                Tool(RECALL.name, RECALL.description, RECALL.parameters,
                     lambda args, heard="": self.recall(heard), with_heard=True),
                Tool(FORGET.name, FORGET.description, FORGET.parameters,
                     lambda args, heard="": self.forget(heard), with_heard=True)]


def prompt_lines(call: str, notes: list[str], profile: str = "", name: str = "") -> str:
    """For the instructions when that person is talking to it: what it knows about them, and only them."""
    if not (notes or profile or name):
        return ""
    out = "\n\nAbout the person you're talking with"
    out += f" ({name})" if name else ""
    out += (": use this now and then for a warm, personal touch when it fits; never recite it, never quote it back, "
            "and never mention it to anyone else.")
    if name:
        out += f" Their name is {name}; use it now and then."
    if notes:
        out += " They asked you to remember: " + "; ".join(notes) + "."
    if profile:
        out += " Your impression of them from the air: " + profile
    return out


# words that may follow a station's own closing call ("...W1ABC, clear and monitoring")
SIGNOFF = frozenset("over out clear clearing and monitoring listening mobile portable base 73 seventy three seventy-three "
                    "standing by qrt qrz for id the repeater".split())
# words after a call opening the transmission that make it the speaker's ("W1ABC, hey Iris, ...")
OPENER = frozenset("hey hi hello ok okay remember forget".split())
# words that make the call just after them a mention, not an ID ("have you heard W1ABC", "remember KC1ABC")
MENTION = frozenset("heard hear about was is did does has seen see know remember forget look lookup up ask tell call "
                    "for of with from like when where whether if".split())


def own_id(text: str) -> str | None:
    """The station that clearly IDed in a transmission, or None: "this is W1ABC" / "de W1ABC" / "W1ABC here", or its
    own call closing the transmission ("...that's it, W1ABC"). A lone call after "back to", "go ahead", "roger"... is
    the other station's, so not taken. Several different calls closing it: nobody."""
    calls, toks = find_calls(text)
    if not calls:
        return None
    low = [t.lower() for t in toks]
    spelled = set(PHON) | set(NUM)

    def end_of(c: str, pos: int) -> int:      # the token after the callsign ("W1ABC" or "W 1 A B C" / phonetics)
        i = pos
        while i < len(low) and (low[i] == c.lower() or low[i] in spelled or re.fullmatch(r"[a-z]|\d", low[i])):
            i += 1
        return max(i, pos + 1)
    for c, pos in calls:
        before = " ".join(low[max(0, pos - 2):pos])
        after = " ".join(low[end_of(c, pos):end_of(c, pos) + 2])
        if re.search(r"(?:this is|\bde)$", before) or re.match(r"(?:here|mobile|portable|for id|clear)\b", after):
            return c
    c, pos = calls[0]
    if (pos == 0 and end_of(c, pos) < len(low) and low[end_of(c, pos)] in OPENER
            and all(p2 > end_of(c, pos) for _, p2 in calls[1:])):
        return c                             # opening with its call: "W1ABC, hey Iris..." / "W1ABC remember..."
    c, pos = calls[-1]
    if any(t not in SIGNOFF for t in low[end_of(c, pos):]):   # more talk after it: not a closing ID
        return None
    if pos and low[pos - 1] in MENTION:      # "have you heard W1ABC", "when was W1ABC on": someone else's
        return None
    if HANDOFF.search(" ".join(low[max(0, pos - 4):pos])):
        return None                          # "back to you, W1ABC": the other station
    return c
