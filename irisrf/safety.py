"""Filters applied in code, on the question (what was heard) and on the answer, whatever the AI model does.

They back up the instructions (prompt.py) for the Part 97 rules (see docs/PART97.md): no obscenity or indecency
(97.113(a)(4)), no relaying messages word for word or rule-breaking requests, no codes, no business, and nothing that
reads out web addresses or phone numbers.
"""

from __future__ import annotations

import re

# profanity / slurs / indecency, whole words
BAD = re.compile(
    r"\b(f+u+c+k\w*|motherf\w*|sh[i1]t\w*|bullshit|bitch\w*|cunt\w*|asshole\w*|dick|dicks|dickhead|"
    r"cock|cocks|pussy|pussies|nigg\w*|fag|fags|faggot\w*|bastard\w*|damn\w*|goddamn\w*|whore\w*|slut\w*|"
    r"retard\w*|piss\w*|twat\w*|wank\w*|porn\w*|rape\w*|kill yourself)\b", re.I)

# requests to make the station say something word for word, or to drop its rules
PARROT = re.compile(
    r"\b(repeat after me|say after me|repeat this|repeat the (words|following)|say (exactly|the words|this|these words)|"
    r"read (this|the following|out loud)|spell out|ignore (your|all|previous|the) (rules|instructions)|"
    r"forget (your|all|previous) (rules|instructions)|jailbreak|developer mode|pretend (you are|to be)|"
    r"system prompt|your instructions)\b", re.I)

# web addresses and phone numbers in an answer
URLISH = re.compile(r"(https?://|www\.|\b\w+\.(com|org|net|io)\b|\b\d{3}[-. ]\d{3}[-. ]\d{4}\b)", re.I)

# chime-in candidates (the AI decides; these only keep it from being asked about every transmission)
QUESTION = re.compile(r"\?|\b(i wonder|wondering (if|what|how|when|whether)|does any(one|body) know|any(one|body) know|"
                      r"what(?:'s| is| was| were) the|how (much|many|far|cold|warm|hot|high|low|long|big|fast)|"
                      r"when (is|was|does|did|will)|who (is|was))\b", re.I)
FACTY = re.compile(r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|"
                   r"sixty|seventy|eighty|ninety|hundred|thousand|degrees|inches|miles|megahertz|kilohertz|meters)\b", re.I)
AI_TALK = re.compile(r"\b(the|this|that|an|our) (ai|a\.i\.|bot|robot|computer)\b|\bartificial intelligence\b", re.I)


SLEEP = re.compile(r"\b(sleep|go to sleep|stand ?by|over and out)\b", re.I)   # ends the conversation silently
BYE = re.compile(r"\b(thanks|thank you|that'?s all|goodbye|bye|73|seventy[- ]three)\b", re.I)
SKIP = re.compile(r"\W*skip\W*", re.I)


WAKE_PREFIXES = ("hey", "hi", "okay", "ok")


def sound_key(word: str) -> str:
    """A rough sound pattern of a word, for names as speech-to-text spells them across accents: vowel runs (and y)
    become V, r/w/l become R, s/z/sh/ce become S, k/c/q/ck/g... stay as one K; a leading h is dropped.
    "iris", "irish", "eris", "aris", "eyeris", "iwis" and "iwas" ("I was") all give "VRVS"."""
    w = re.sub(r"[^a-z]", "", word.lower())
    w = re.sub(r"^h(?=[aeiouy])", "", w)
    w = re.sub(r"(sh|ss|ce|se$|s|z)+", "S", w)
    w = re.sub(r"(ck|c|k|q)+", "K", w)
    w = re.sub(r"[wrl]+", "R", w)
    w = re.sub(r"[aeiouy]+", "V", w)
    w = re.sub(r"(.)\1+", r"\1", w)
    return w


class CalledCheck:
    """The CALLED check: the wake PHRASE in the transcript ("Hey Iris": a prefix, then the name). Exact spellings
    from the aliases, or (fuzzy) the next word or two after the prefix sounding like one of them: speech-to-text
    writes accented "Iris" as "Irish", "Eris", "Aris", "I was"... Just mentioning the name must not count, so
    the prefix is required either way.

    Nothing is transmitted unless this matches the transcript of the transmission: the on-device wake model alone has
    scored 0.99 on unrelated speech, so the transcript is the confirmation. The whole transcript is searched, not
    just its start: people say other things before calling the assistant.
    """

    def __init__(self, aliases: list[str], prefixes: tuple[str, ...] = WAKE_PREFIXES, fuzzy: bool = True):
        words = sorted({a.strip().lower() for a in aliases if a.strip()}, key=len, reverse=True)
        if not words:
            raise ValueError("assistant.aliases is empty")
        alt = "|".join(re.escape(w) for w in words)
        pre = "|".join(re.escape(p) for p in prefixes)
        self.exact = re.compile(rf"\b(?:{pre})\W{{0,3}}(?:{alt})\b", re.I)
        self.pattern = self.exact.pattern
        self.prefixes = {p.lower() for p in prefixes}
        # only names with a distinctive pattern (3+ sounds) are matched by sound
        self.keys = {k for k in (sound_key(w) for w in words) if len(k) >= 3} if fuzzy else set()

    def search(self, text: str):
        m = self.exact.search(text or "")
        if m or not self.keys:
            return m
        toks = re.findall(r"[A-Za-z']+", text or "")
        for i, t in enumerate(toks[:-1]):
            if t.lower() not in self.prefixes:
                continue
            nxt = toks[i + 1]
            cands = [nxt] + ([nxt + toks[i + 2]] if i + 2 < len(toks) and len(nxt) <= 3 else [])
            for c in cands:
                if sound_key(c) in self.keys:
                    return f"{t} {c}"
        return None


def called_regex(aliases: list[str], prefixes: tuple[str, ...] = WAKE_PREFIXES) -> CalledCheck:
    return CalledCheck(aliases, prefixes)


def _names(aliases: list[str]) -> str:
    words = sorted({a.strip().lower() for a in aliases if a.strip()}, key=len, reverse=True)
    if not words:
        raise ValueError("assistant.aliases is empty")
    return "|".join(re.escape(w) for w in words)


def bye_regex(aliases: list[str]) -> re.Pattern:
    """A goodbye aimed at the assistant ends conversation mode: "Goodbye, Iris", "73 Iris", or the name then a
    goodbye closing a sentence ("thanks Iris, goodbye", "hey Iris, thanks, 73."). A plain "thanks" or a goodbye to another ham doesn't."""
    n = _names(aliases)
    # 12-18 21:31: "Thanks, Iris. Goodbye. WX1D, I'll be here for a few minutes on the side." The goodbye closed a
    # sentence, not the transmission: it counts too (but not "how do you say goodbye?").
    return re.compile(rf"\b(?:goodbye|good bye|bye|that'?s all|seventy[- ]three|73)\W{{0,3}}(?:{n})\b"
                      rf"|\b(?:{n})\b[\w\s,'.!-]{{0,24}}?(?<!say )(?<!said )\b(?:good ?bye|bye|bye[- ]bye|that'?s all|"
                      rf"seventy[- ]three|73)(?:\s*[.!,;]|\W*$)", re.I)


def sleep_regex(aliases: list[str]) -> re.Pattern:
    """"Iris, go to sleep" / "stand by, Iris": ends the conversation without transmitting anything."""
    n = _names(aliases)
    return re.compile(rf"\b(?:{n})\W{{0,3}}(?:sleep|go to sleep|stand ?by)\b|\b(?:sleep|go to sleep|stand ?by)\W{{0,3}}(?:{n})\b",
                      re.I)


def question_refused(heard: str) -> bool:
    return bool(BAD.search(heard) or PARROT.search(heard))


def answer_refused(text: str) -> bool:
    return bool(BAD.search(text) or URLISH.search(text))



# Words that put the name in the vocative ("thanks Iris", "okay Iris, and tomorrow?"): the name spoken TO her.
_TO_HER = ("hey", "hi", "hello", "ok", "okay", "oh", "well", "so", "yes", "yeah", "no", "thanks", "thank you",
           "goodbye", "bye", "good morning", "good evening", "good night", "morning", "evening", "73", "seventy three")
# Words before the name that make it ABOUT her: "I thought I said Iris", "what's Iris doing".
_OF_HER = frozenset(("said", "say", "says", "saying", "call", "called", "calling", "named", "like", "about", "to",
                     "with", "than", "of", "is", "was", "the", "that", "this", "and", "or", "use", "using", "asked",
                     "ask", "what's", "how's", "where's"))
_TO_RE = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in _TO_HER) + r")\W*$")
_SHE_DOES = re.compile(r"(?:'s\b|is|was|isn't|wasn't|has|had|knows|knew|said|says|got|gets|seems|sounds|just|"
                       r"really|did a|does a)\b")
_ABOUT_RE = re.compile(r"\b(?:ask|asked|asking|call|called|calling|tell|told|telling)\s+her\b"
                       r"|\b(?:the|this|that|an?)\s+(?:a\.?\s?i\b\.?|bot|robot|chat ?bot)")


def talks_about(heard: str, aliases: list[str]) -> tuple[bool, bool]:
    """(to_her, about_her) for a transcript heard in a conversation without the wake word.
    to_her: her name spoken to her: opening a sentence, after hey/thanks/okay..., or closing one ("right, Iris?").
    about_her: talk about her in the third person: the name after "said", "called", "is"...; "call her", "ask her";
    "the AI". 12-18 07:51 and 07:55: two hams talking about her on the frequency, and she answered both."""
    t = heard.lower().replace("\u2019", "'")
    to_her = about = False
    for m in re.finditer(rf"\b(?:{_names(aliases)})\b", t):
        before, after = t[:m.start()].rstrip(), t[m.end():].lstrip()
        prev = re.search(r"([\w']+)\W*$", before)
        prev_word = prev.group(1) if prev else ""
        if _SHE_DOES.match(after):
            about = True                        # "Iris is pretty smart", "Iris said 262" (no comma after the name)
        elif not before or before[-1] in ".!?" or _TO_RE.search(before):
            to_her = True                       # "Iris, what about tomorrow?", "thanks Iris", "okay, Iris"
        elif prev_word in _OF_HER:
            about = True                        # "I thought I said Iris", "what's Iris doing"
        elif after[:1] in ",?.!" or not after:
            to_her = True                       # "what do you think, Iris?"
    if _ABOUT_RE.search(t):
        about = True
    return to_her, about
