"""Write the text lists for synthetic wake-word training data.

usage: make_texts.py "hey iris" [OUTDIR]

  positive.txt      the phrase with different punctuation/casing (TTS reads them a little differently)
  adversarial.txt   near misses: the name alone, "hey <other name>", rhymes and sound-alikes, the greeting alone
  (plus the lines of texts/near_<name>.txt, hand-picked near misses, if that file exists)
  adv2_{train,test}.txt  phonetic neighbors of the name from the CMU Pronouncing Dictionary in sentence frames
                    (needs `pip install pronouncing`; the CMU dictionary is BSD-licensed)
Ham-radio chatter negatives come from texts/make_ham.py.
"""

from __future__ import annotations

import random
import re
import sys
from pathlib import Path


def positives(phrase: str) -> list[str]:
    p = phrase.strip().lower()
    words = p.split()
    variants = {p, p + ".", p + "!", p + "?", p + ",", p.title(), p.title() + ".", p.title() + "!"}
    if len(words) > 1:
        comma = words[0] + ", " + " ".join(words[1:])
        variants |= {comma, comma + ".", comma.title() + "!", comma.capitalize() + "?"}
    return sorted(variants) * 2


def edit_distance(a: list[str], b: list[str]) -> int:
    d = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, y in enumerate(b, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (x != y))
    return d[-1]


def neighbors(name: str, limit: int = 400) -> list[str]:
    import pronouncing
    pronouncing.init_cmu()
    target = pronouncing.phones_for_word(name)
    if not target:
        print(f"'{name}' is not in the CMU dictionary: no phonetic neighbors", file=sys.stderr)
        return []
    tp = re.sub(r"\d", "", target[0]).split()
    out = []
    for w, p in pronouncing.pronunciations:
        if not re.fullmatch(r"[a-z']+", w) or w == name:
            continue
        ph = re.sub(r"\d", "", p).split()
        if len(ph) <= len(tp) + 3 and any(edit_distance(ph[i:i + len(tp)], tp) <= 1
                                          for i in range(max(1, len(ph) - len(tp) + 1))):
            out.append(w)
    return sorted(set(out))[:limit]


def main() -> None:
    phrase = sys.argv[1] if len(sys.argv) > 1 else "hey iris"
    out = Path(sys.argv[2] if len(sys.argv) > 2 else Path(__file__).parent / "work" / "texts")
    out.mkdir(parents=True, exist_ok=True)
    words = phrase.lower().split()
    greeting, name = (words[0], " ".join(words[1:])) if len(words) > 1 else ("", words[0])
    (out / "positive.txt").write_text("\n".join(positives(phrase)) + "\n")
    rng = random.Random(0)
    others = ["greg", "rick", "guys", "bob", "doc", "siri", "alexa", "google", "jarvis", "sam", "dan", "chris",
              "iris", "grace", "eric", "gris", "ira", "irene", "virus", "ivan", "rob", "rock", "there", "you"]
    near = neighbors(name.split()[-1]) if name else []
    adv = {name, name + ".", name.title() + "!", f"a {name}", "okay", "okay."}
    if greeting:
        adv |= {greeting, greeting + ".", f"{greeting} there", f"{greeting}, how are you"}
    for o in others:
        if o != name:
            adv.add(f"{greeting} {o}".strip())
    for w in near:
        adv.add(f"{greeting} {w}".strip())
    extra = Path(__file__).parent / "texts" / f"near_{name.replace(' ', '_')}.txt"
    if extra.exists():
        adv |= {l.strip() for l in extra.read_text().splitlines() if l.strip() and not l.startswith("#")}
    # nothing that sounds like the phrase itself: "<greeting> <name>...", "hay <name>..." (e.g. "hey irises")
    too_close = re.compile(rf"\b({re.escape(greeting or 'hey')}|hey|hay)\W+{re.escape(name)}") if name else None
    adv = {a for a in adv if not (too_close and too_close.search(a.lower()))}
    (out / "adversarial.txt").write_text("\n".join(sorted(adv)) + "\n")
    if near:
        frames = ["{a} {g}", "the {g}", "a {g}", "{g}", "{a}, {g}", "{g} {g2}", "they {g}", "it was {g}",
                  "I said {a} {g}", "{a} my {g}", "{g} again", "today {g}"]
        greet = [greeting or "hey", "hey", "hay", "say", "they", "a"]
        sents = set()
        while len(sents) < min(3000, 30 * len(near)):
            sents.add(rng.choice(frames).format(a=rng.choice(greet), g=rng.choice(near), g2=rng.choice(near)))
        sents = sorted(s for s in sents if not re.search(rf"\b{re.escape(phrase.lower())}\b", s)
                       and not (too_close and too_close.search(s.lower())))
        rng.shuffle(sents)
        k = len(sents) // 10
        (out / "adv2_test.txt").write_text("\n".join(sorted(sents[:k])) + "\n")
        (out / "adv2_train.txt").write_text("\n".join(sorted(sents[k:])) + "\n")
    print("wrote", ", ".join(p.name for p in sorted(out.glob("*.txt"))), "to", out)


if __name__ == "__main__":
    main()
