"""Generate ham-radio-style negative phrases (callsigns, phonetics, procedure words).

usage: make_ham.py N SEED [PHRASE]
  with PHRASE, every line ends with it ("this is W1ABC, hey iris"): positives with radio talk before the phrase
"""
import random
import sys

rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 0)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 600

PHON = dict(A="alpha", B="bravo", C="charlie", D="delta", E="echo", F="foxtrot", G="golf", H="hotel",
            I="india", J="juliett", K="kilo", L="lima", M="mike", N="november", O="oscar", P="papa",
            Q="quebec", R="romeo", S="sierra", T="tango", U="uniform", V="victor", W="whiskey",
            X="x-ray", Y="yankee", Z="zulu")
DIG = "zero one two three four five six seven eight nine".split()
L = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def call():
    p = rng.choice(["K", "W", "N", "A", "KD", "KE", "KC", "WB", "WA", "N", "K", "W", "AB", "KF", "KJ"])
    return p + str(rng.randrange(10)) + "".join(rng.choice(L) for _ in range(rng.choice([1, 2, 3, 3])))


def say_call(c):
    mode = rng.random()
    out = []
    for ch in c:
        if ch.isdigit():
            out.append(DIG[int(ch)])
        elif mode < 0.6:
            out.append(PHON[ch])
        else:
            out.append(ch)
    return " ".join(out)


def freq():
    return rng.choice(["four four six point two seven five", "one four six point five two",
                       "one four seven point three three", "four four zero point one", "one forty six fifty two",
                       "two meters", "seventy centimeters", "the repeater", "simplex"])


T = [
    "this is {c}", "{c} this is {c2}", "{c} clear", "{c} listening", "{c} monitoring",
    "{c} for ID", "{c} mobile", "{c} portable", "go ahead {c}", "roger roger", "roger that {c}",
    "copy that", "copy that, over", "over", "back to you, over", "that's a roger, over",
    "you're five by nine", "you're full quieting into the repeater", "you're a little scratchy",
    "you're breaking up, say again", "say again your last", "QSL", "seventy three", "seventy three, {c} clear",
    "C Q C Q C Q, this is {c}", "CQ CQ CQ {c} calling CQ", "any stations, this is {c}",
    "this is {c} net control", "good evening and welcome to the net", "are there any check ins",
    "check in please, {c}", "{c} checking in, no traffic", "nothing for the net",
    "is the frequency in use", "this is {c}, testing", "radio check", "how copy", "good copy",
    "{c} on {f}", "meet me on {f}", "let's move to {f}", "PL one hundred hertz", "tone one hundred",
    "thanks for the contact", "the weather here is sunny", "I'm running fifty watts",
    "my antenna is a dipole", "the band is open", "signal report please", "your signal is good",
    "standing by", "{c} standing by", "hey {name}, how are you", "hey there {name}", "hey {c}",
    "hello {name}, good morning", "good morning {name}", "hey, what's the weather like",
    "hey ham radio operators", "the ham fest is saturday", "I'll see you at the hamfest",
    "he passed his ham exam", "said he was a ham", "that's a sad story", "sad to hear that",
    "hey, that's sad", "say hello to {name}", "hey Sam, this is {c}", "Sam, are you there",
    "hey Dan, you copy", "this is {c}, Sam, go ahead", "kilo {name}", "whiskey tango foxtrot",
    "mike check", "echo test", "{c} identifying", "emergency traffic only", "break break",
    "is there a relay station", "I copy you about fifty percent", "QRZ", "QRM on the frequency",
    "QSY to {f}", "the repeater is down", "nice signal from {name}", "let me get that callsign again",
]
NAMES = ["Sam", "Dan", "Pam", "Hank", "Stan", "Sadie", "Adam", "Ham", "Bill", "Jim", "Steve",
         "Sandy", "Tom", "Mike", "Dave", "Harry", "Hal", "Sal", "Cam", "Max", "Jack"]

seen = set()
while len(seen) < N:
    t = rng.choice(T).format(c=say_call(call()), c2=say_call(call()), f=freq(), name=rng.choice(NAMES))
    seen.add(t)
suffix = sys.argv[3] if len(sys.argv) > 3 else ""
for t in sorted(seen):
    print(f"{t}, {suffix}" if suffix else t)
