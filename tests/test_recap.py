"""Net recaps (recap.py)."""
import os

from irisrf.recap import Recap


class FakeLLM:
    def __init__(self, reply="Five checked in. Topics: antennas, the hamfest. Most liked the new J-pole."):
        self.reply, self.asked = reply, []

    def chat(self, instructions, question):
        self.asked.append((instructions, question))
        return self.reply


def test_keeps_prunes_and_recaps(tmp_path):
    llm = FakeLLM()
    r = Recap(str(tmp_path / "recap.jsonl"), llm=llm, keep_hours=2)
    r.hear("this is W1ROM checking in, I put up a new J-pole and it works great", now=1000.0)
    r.hear("KC1NZD here, I think J-poles are fine but a Yagi is better", now=1000.0 + 3600)
    assert oct(os.stat(tmp_path / "recap.jsonl").st_mode & 0o777) == "0o600"
    out = r.recap("hey Iris recap the net", hours=3, now=1000.0 + 3700)
    assert out["transmissions"] == 2 and out["stations_ided"] == 2 and "J-pole" in out["recap"]
    instr, q = llm.asked[0]
    assert "no callsigns" in instr and "W1ROM" not in q.split("\n")[0]       # not attributed by default
    r.hear("W1ROM again", now=1000.0 + 3 * 3600)                             # prunes the 1000.0 one (> 2 h)
    r._prune(1000.0 + 3 * 3600)
    assert all(x["t"] > 1000.0 for x in r.since(0))


def test_callers_and_attribution(tmp_path):
    llm = FakeLLM()
    r = Recap(str(tmp_path / "recap.jsonl"), llm=llm, callers=["WX1D"], attribute=True)
    r.hear("this is W1ROM, the hamfest was a lot of fun", now=100.0)
    assert r.recap("hey Iris recap the net", now=200.0).get("error")                 # no callsign said
    assert r.recap("this is KC1NZD, hey Iris recap the net", now=200.0).get("refused")
    out = r.recap("this is WX1D, hey Iris recap the net", now=200.0)
    assert out["recap"] and "callsign of who said it" in llm.asked[-1][0] and "W1ROM" in llm.asked[-1][1]


def test_nothing_heard_and_no_model(tmp_path):
    r = Recap(str(tmp_path / "recap.jsonl"))
    assert "Nothing" in r.recap("recap", now=100.0)["note"]
    r.hear("this is W1ROM, nice evening on the repeater", now=100.0)
    assert "counts" in r.recap("recap", now=200.0)["note"]
