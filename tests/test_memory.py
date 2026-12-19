"""Opt-in notes, overheard personality sketches and names (memory.py)."""
import os
import threading
import time

from irisrf.memory import Memory, own_id, prompt_lines


class FakeLLM:
    def __init__(self, reply="Dry humor, a storyteller; into muzzleloaders; enjoys a ribbing."):
        self.reply, self.asked, self.done = reply, [], threading.Event()

    def chat(self, instructions, question):
        self.asked.append((instructions, question))
        self.done.set()
        return self.reply


def mem(tmp_path, **kw):
    return Memory(str(tmp_path / "memory.json"), **kw)


def test_remember_only_for_the_one_callsign_said(tmp_path):
    m = mem(tmp_path)
    r = m.remember("shoots a .45 caplock", "KC1UCX here, hey Iris, remember I shoot a .45 caplock")
    assert r["saved"] and m.notes("KC1UCX") == ["shoots a .45 caplock"]
    assert oct(os.stat(tmp_path / "memory.json").st_mode & 0o777) == "0o600"
    # two calls, none known from the conversation: nothing saved, it asks
    assert "error" in m.remember("hates the AI", "W1ROM, KC1NZD, hey Iris remember he hates the AI")
    assert "error" in m.remember("likes boats", "hey Iris remember I like boats")      # no call at all
    assert m.notes("W1ROM") == [] and m.notes("KC1NZD") == []


def test_conversation_caller_is_used_and_cannot_be_swapped(tmp_path):
    m = mem(tmp_path, conv_call=lambda: "W1ROM")
    assert m.remember("on Sebago Lake", "remember I'm on Sebago Lake")["callsign"] == "W1ROM"
    # naming someone else while a conversation with W1ROM is open: not theirs to file
    assert m.speaker("remember KC1NZD likes cruises") is None       # only mentioned: nobody, not KC1NZD
    assert m.speaker("W1ROM and KC1NZD") == "W1ROM"                  # the known caller among several


def test_a_call_that_is_only_mentioned_is_not_the_speaker(tmp_path):
    """On the air 12-19: "When was W1ROM last on the air?" got "Goodbye, Dana" (the asker wasn't W1ROM)."""
    m = mem(tmp_path, names={"W1ROM": "Dana"})
    for q in ("When was W one R O M last on the air?", "Have you heard W1ROM today?", "what do you know about W1ROM",
              "look up W1ROM", "remember W1ROM likes boats", "is W1ROM on", "Hey Iris, did KC1NZD check in"):
        assert m.speaker(q) is None, q
    assert m.speaker("Hey Iris, when was KC1NZD on? This is W1ROM.") == "W1ROM"
    assert m.speaker("Hey Iris, how cold is it. W1ROM mobile") == "W1ROM"
    assert m.speaker("what's the weather, W 1 R O M") == "W1ROM"
    assert m.speaker("W1ROM, hey Iris, what's the weather") == "W1ROM"
    assert m.speaker("W one R O M K C one U C X. Hey, Dana, how many stations have you heard") is None   # two calls
    known = mem(tmp_path, conv_call=lambda: "KC1HBL")
    assert known.speaker("When was W1ROM last on the air?") is None   # someone else mentioned mid-conversation


def test_bad_facts_and_limits(tmp_path):
    m = mem(tmp_path)
    assert "error" in m.remember("call me at 207-555-1212", "KB1EZW remember my number")
    for i in range(14):
        m.remember(f"fact {i}", "KB1EZW remember")
    assert len(m.notes("KB1EZW")) == 12 and m.notes("KB1EZW")[-1] == "fact 13"


def test_forget_me_deletes_and_stops_sketches_until_they_ask_again(tmp_path):
    llm = FakeLLM()
    m = mem(tmp_path, llm=llm)
    m.remember("likes a hard time", "W1ROM remember you can give me a hard time")
    assert m.forget("W1ROM here, hey Iris forget me")["forgotten"]
    assert m.notes("W1ROM") == [] and m.profile("W1ROM") == ""
    m.hear("W1ROM here, " + "talking about boats and radios and the weather today " * 40)
    assert not llm.done.wait(0.3)                                    # opted out: no sketch
    m.remember("on Sebago Lake", "W1ROM remember I'm on Sebago Lake")   # asking to be remembered again
    assert m.notes("W1ROM") == ["on Sebago Lake"]


def test_sketch_from_clear_ids_only_then_used_for_that_person(tmp_path):
    llm = FakeLLM()
    m = mem(tmp_path, llm=llm, names={"kc1ucx": "Al"})
    long = "I used to shoot the caplock aggregate with a .45 Thompson Center lock and a slow twist barrel " * 3
    m.hear(long + " back to you KC1UCX")                             # someone handing over: not KC1UCX's words
    m.hear(long + " this is W1ROM")                                   # W1ROM's, but not enough yet
    assert not llm.done.is_set()
    for _ in range(6):
        m.hear(long + " this is KC1UCX")
    assert llm.done.wait(2)
    for _ in range(50):
        if m.profile("KC1UCX"):
            break
        time.sleep(0.02)
    assert m.profile("KC1UCX").startswith("Dry humor")
    assert "KC1UCX" in llm.asked[0][1] and "W1ROM" not in llm.asked[0][1]
    assert m.profile("W1ROM") == ""
    lines = prompt_lines("KC1UCX", m.notes("KC1UCX"), m.profile("KC1UCX"), m.name("KC1UCX"))
    assert "Their name is Al" in lines and "Dry humor" in lines and "never mention it to anyone else" in lines
    people = {p["call"]: p for p in m.listing()}
    assert people["KC1UCX"]["name"] == "Al" and people["KC1UCX"]["profile"]
    assert m.delete("KC1UCX", what="profile") and m.profile("KC1UCX") == ""


def test_recall_includes_notes_and_impression(tmp_path):
    m = mem(tmp_path, names={"W1ROM": "Dana"})
    m.remember("on Sebago Lake", "W1ROM remember I'm on Sebago Lake")
    r = m.recall("hey Iris what do you know about me, W1ROM")
    assert r["they_asked_you_to_remember"] == ["on Sebago Lake"] and r["name"] == "Dana"


def test_own_id():
    assert own_id("It shoots really well. This is KC1UCX.") == "KC1UCX"
    assert own_id("that's it for me, back to you W1ROM") is None
    assert own_id("Okay, very good, that's it, W 1 R O M") == "W1ROM"
    assert own_id("Roger roger, KB1EZW") is None
    assert own_id("KC1UCX, how's the weather up there, I've got 29 degrees and sunny here") is None
    assert own_id("Kilo Charlie one November Zulu Delta, clear and listening") == "KC1NZD"
    assert own_id("Have you heard W1ROM today") is None and own_id("I was talking with KC1NZD") is None


def test_old_notes_format_still_loads(tmp_path):
    import json
    (tmp_path / "memory.json").write_text(json.dumps({"W1ROM": [{"t": 1, "time": "x", "text": "on Sebago Lake"}]}))
    assert mem(tmp_path).notes("W1ROM") == ["on Sebago Lake"]
