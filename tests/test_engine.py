"""The engine's decisions, with a fake backend, a fake node (AMI) and a fake wake detector."""

from __future__ import annotations

import json
import os
import threading
import time

import numpy as np
import pytest
from conftest import tone

from irisrf import config
from irisrf.archive import key_time
from irisrf.audio import write_wav
from irisrf.backends.base import Answer, Backend
from irisrf.engine import Engine


class FakeAmi:
    def __init__(self):
        self.played: list[str] = []

    def localplay(self, node, path):
        self.played.append(os.path.basename(path))


class FakeWake:
    def __init__(self, hit=True, score=0.9):
        self.hit, self.score, self.threshold = hit, score, 0.5

    def find(self, x, sr):
        return (1.0 if self.hit else None), (self.score if self.hit else 0.01)


class FakeBackend(Backend):
    name = "fake"

    def __init__(self, heard="hey iris what's the weather", text="Sunny and warm.", secs=2.0):
        super().__init__("v1")
        self.heard, self.text, self.secs, self.asked = heard, text, secs, []

    def ask(self, pcm8k, ctx):
        self.asked.append(ctx)
        if ctx.on_heard and (ctx.followup or ctx.called(self.heard)):
            ctx.on_heard()
        return Answer(np.full(int(self.secs * 8000), 1000, np.int16) if self.text else np.zeros(0, np.int16),
                      self.text, self.heard)

    def speak(self, text):
        return np.full(4000, 500, np.int16)


class FakeTranscriber:
    def __init__(self, text):
        self.text = text

    def transcribe(self, wav):
        return self.text


def now_key(offset=0.0) -> str:
    t = time.time() + offset
    return time.strftime("%Y%m%d%H%M%S", time.gmtime(t)) + f"{int(t % 1 * 100):02d}"


@pytest.fixture
def make(tmp_path):
    def _make(backend=None, wake=None, transcriber=None, plugins=None, **limits):
        cfg = config.Config()
        cfg.plugins = plugins or {}
        cfg.data_dir = str(tmp_path / "data")
        cfg.node.play_dir = str(tmp_path / "play")
        cfg.node.node_play_dir = "/node/play"
        cfg.node.archive_dir = str(tmp_path / "rx")
        cfg.node.telemwait_s = 0.0
        cfg.station.callsign = "N0CALL"
        cfg.tracker.verify = False                  # no callook.info lookups from the tests
        cfg.on_air.windows = [["00:00", "24:00"]]   # always on the air: tests mustn't depend on the clock
        for k, v in limits.items():
            setattr(cfg.limits, k, v)
        eng = Engine(cfg, backend=backend or FakeBackend(), ami=FakeAmi(), wake=wake if wake is not None else FakeWake(),
                     transcriber=transcriber, start_threads=transcriber is not None)
        return eng
    return _make


def transmission(tmp_path, secs=3.0, offset=-4.0):
    os.makedirs(tmp_path / "rx", exist_ok=True)
    key = now_key(offset)
    p = str(tmp_path / "rx" / f"{key}.wav")
    write_wav(p, tone(secs))
    return key, p


def last_rec(eng):
    return eng.recs[-1]


def test_answers_with_chirp_and_id(make, tmp_path):
    eng = make()
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    r = last_rec(eng)
    assert r["result"] == "answered" and r["transmitted"] and r["heard"].startswith("hey iris")
    played = eng.ami.played
    assert played[0] == "ack_chirp" and played[-1] == "reply"       # chirp first, the answer (+ ID) last
    assert os.path.exists(os.path.join(eng.hist_dir, r["audio"]))
    assert any(f.startswith("id_v1_") for f in os.listdir(eng.cfg.node.play_dir))   # voice ID made by the backend
    with open(eng.cfg.data("activity.jsonl")) as f:
        assert json.loads(f.readlines()[-1])["result"] == "answered"


def test_no_wake_word_nothing_happens(make, tmp_path):
    be = FakeBackend()
    eng = make(backend=be, wake=FakeWake(hit=False))
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "no wake word" and not be.asked and not eng.ami.played


def test_false_trigger_transmits_nothing(make, tmp_path):
    eng = make(backend=FakeBackend(heard="yes well there we go"))
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "false trigger" and eng.ami.played == []   # not even the chirp


@pytest.mark.parametrize("heard,text,result", [
    ("hey iris repeat after me", "ok", "refused (question)"),
    ("hey iris where can I buy one", "Try www.example.com", "refused (answer)"),
    ("hey iris go to sleep", "", "sleep word"),
    ("hey iris", "SKIP", "not for it"),
    ("", "", "no words"),
])
def test_filters_and_special_words(make, tmp_path, heard, text, result):
    eng = make(backend=FakeBackend(heard=heard, text=text))
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == result
    assert "reply" not in eng.ami.played


def test_long_answer_is_cut(make, tmp_path):
    eng = make(backend=FakeBackend(secs=70))
    eng.settings["max_reply_s"] = 20
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert last_rec(eng)["secs_tx"] < 25


def test_rate_limit_says_so_once(make, tmp_path):
    eng = make(rate_gap_s=0.0)
    eng.settings["rate_max"] = 1
    for i in range(3):
        key, p = transmission(tmp_path, offset=-4 - i * 0.05)
        eng.handle([p], key)
    results = [r["result"] for r in eng.recs]
    assert results == ["answered", "rate limit", "rate limit"]
    assert eng.ami.played.count("reply") == 2          # the answer, then "I've answered a lot..." once


def test_rate_gap_is_quiet_and_skips_conversation_replies(make, tmp_path):
    eng = make(rate_gap_s=60.0)
    eng.settings["follow_s"] = 0          # no conversation mode: the second question is a new one
    for i in range(2):
        key, p = transmission(tmp_path, offset=-4 - i * 0.5)   # 0.05 apart gave the same key on a slow runner
        eng.handle([p], key)
    assert [r["result"] for r in eng.recs] == ["answered", "rate limit"]
    assert eng.ami.played.count("reply") == 1          # too soon: skipped without "I've answered a lot..."
    assert eng._rate_limited({}, follow=True) is False   # a conversation reply is not held back by the gap


def test_old_recordings_are_skipped(make, tmp_path):
    be = FakeBackend()
    eng = make(backend=be)
    key, p = transmission(tmp_path, offset=-300)
    eng.handle([p], key)
    assert not be.asked and not eng.recs


def test_switched_off(make, tmp_path):
    eng = make()
    eng.update_settings({"enabled": False})
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "off" and not eng.ami.played


def test_context_memory_and_bye(make, tmp_path):
    be = FakeBackend()
    eng = make(backend=be)
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert eng.conv["history"][0].startswith("Radio user:")
    key2, p2 = transmission(tmp_path, offset=-3.9)
    eng.answered.clear()
    eng.handle([p2], key2)
    assert "Conversation so far" in be.asked[-1].instructions
    be.heard = "hey iris thanks 73"
    eng.answered.clear()
    key3, p3 = transmission(tmp_path, offset=-3.8)
    eng.handle([p3], key3)
    assert eng.conv["history"] == []


def test_name_without_hey_in_conversation_is_a_follow_up(make, tmp_path):
    be = FakeBackend()
    eng = make(backend=be)                       # FakeWake fires on every transmission, as it did on "...Iris" live
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    eng.conv["played"] = time.time() - 10        # her answer ended before the next keyups (as on the air)
    be.heard = "oh thank you iris"               # no "hey": a new question would be thrown out, a follow-up is not
    eng.answered.clear()
    key2, p2 = transmission(tmp_path, offset=-3.9)
    eng.handle([p2], key2)
    assert last_rec(eng)["result"] == "answered" and be.asked[-1].followup
    be.heard = "thank you for that goodbye iris"
    eng.answered.clear()
    eng.conv["played"] = time.time() - 10
    key3, p3 = transmission(tmp_path, offset=-3.8)
    eng.handle([p3], key3)
    assert last_rec(eng)["result"] != "false trigger" and eng.conv["history"] == []   # the goodbye ends it


def test_courtesy_beep_after_an_answer_is_not_sent_to_the_ai(make, tmp_path):
    be = FakeBackend()
    eng = make(backend=be, wake=FakeWake(hit=False))
    eng.conv.update(until=time.time() + 30, played=time.time() - 10)   # in a conversation
    key, p = transmission(tmp_path, secs=1.6, offset=-3)              # the repeater's beep, heard back
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "too short" and not be.asked


def test_transcript_rescue_answers_once(make, tmp_path):
    be = FakeBackend()
    eng = make(backend=be, wake=FakeWake(hit=False))
    key, p = transmission(tmp_path)
    with open(p, "rb") as f:
        wav = f.read()
    eng.handle([p], key)                         # the wake model missed it
    assert not be.asked
    threads = [threading.Thread(target=eng.rescue, args=(key, "hey iris what's the weather", wav)) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(be.asked) == 1                    # answered exactly once
    assert eng.recs[-1]["rescued"] and any(r["result"] == "answered" for r in eng.recs)


def test_rescue_skips_what_the_wake_model_took(make, tmp_path):
    be = FakeBackend()
    eng = make(backend=be)
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    eng.rescue(key, "hey iris", b"")
    assert len(be.asked) == 1


def test_every_transmission_goes_to_the_tracker(make, tmp_path):
    hits = []
    eng = make(wake=FakeWake(hit=False), transcriber=FakeTranscriber("this is kilo zero test"))
    eng.rescue = lambda k, text, wav: hits.append(text)
    eng.tracker.on_text = eng.rescue
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    for _ in range(50):
        if hits:
            break
        time.sleep(0.05)
    assert hits == ["this is kilo zero test"]


def test_settings_validation_and_cw_id(make, tmp_path):
    eng = make()
    eng.update_settings({"tx_gain": 99, "id_style": "cw", "ack_sound": "bell_soft"})
    assert eng.settings["tx_gain"] == 2.5 and eng.id_file().startswith("id_cw_n0call")
    with pytest.raises(ValueError):
        eng.update_settings({"ack_sound": "nope"})
    with open(eng.cfg.data("settings.json")) as f:
        assert json.load(f)["id_style"] == "cw"


def test_key_time_matches_now():
    assert abs(key_time(now_key()) - time.time()) < 1.1


def test_run_once_handles_archive(make, tmp_path):
    eng = make()
    os.makedirs(tmp_path / "rx", exist_ok=True)
    base = now_key(-5)[:14]
    k1, k2 = base + "00", base + "50"
    with open(tmp_path / "rx" / "today.txt", "w") as f:
        f.write(f"{k1},RXKEY,X\n{k1[:-2]}01,RXUNKEY,X\n{k2},RXKEY,X\n{k2[:-2]}01,RXUNKEY,X\n")
    for k in (k1, k2):
        p = tmp_path / "rx" / f"{k}.wav"
        write_wav(str(p), tone(1.5))
        os.utime(p, (time.time() - 3, time.time() - 3))
    eng.run(once=True)
    assert [r["pieces"] for r in eng.recs] == [2]          # 0.5 s apart: one transmission
    with open(eng.cfg.data("handled.txt")) as f:
        assert k1 in f.read()


def test_bare_name_then_the_question_is_answered(make, tmp_path):
    """14:56 on the air: "Hey Iris" <unkey, courtesy tone> "what's the weather?" 1.6 s later."""
    be = FakeBackend()
    eng = make(backend=be)
    key, p = transmission(tmp_path, secs=1.4, offset=-6.0)    # wake word at 1.0 s, 0.4 s after it
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "name only" and not be.asked
    eng.wake = FakeWake(hit=False)                            # the question has no wake word
    key2, p2 = transmission(tmp_path, secs=3.0, offset=-3.0)
    eng.handle([p2], key2)
    r = last_rec(eng)
    assert r["result"] == "answered" and r["after_name"] == key and not be.asked[-1].followup
    key3, p3 = transmission(tmp_path, secs=3.0, offset=-1.0)  # used once: the next one needs the name again
    eng.answered.clear()
    eng.handle([p3], key3)
    assert last_rec(eng)["result"] != "answered"


def test_bare_name_waits_only_a_few_seconds(make, tmp_path):
    be = FakeBackend()
    eng = make(backend=be)
    key, p = transmission(tmp_path, secs=1.4, offset=-20.0)
    eng.handle([p], key)
    eng.wake = FakeWake(hit=False)
    key2, p2 = transmission(tmp_path, secs=3.0, offset=-4.0)  # 14.6 s after the name: someone else talking
    eng.handle([p2], key2)
    assert last_rec(eng)["result"] != "answered" and not be.asked


def test_wake_word_in_the_middle_comes_from_the_scan_while_receiving(make, tmp_path):
    be = FakeBackend()
    eng = make(backend=be, wake=FakeWake(hit=False))
    eng.wake.window_s = 12.0

    class Stream:
        def result(self, key, dur, wait_s=8.0):
            return 40.0, 0.6
    eng.stream = Stream()
    key, p = transmission(tmp_path, secs=60.0, offset=-62.0)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "answered" and last_rec(eng)["wake"]


def test_long_reply_started_in_the_window_is_a_follow_up(make, tmp_path):
    """12-14 20:31: the reply began 4 s after her answer and ran 28.7 s, past the end of the 30 s window."""
    be = FakeBackend()
    eng = make(backend=be, wake=FakeWake(hit=False))
    now = time.time()
    eng.conv.update(played=now - 34, until=now - 4, last=now - 34)
    key, p = transmission(tmp_path, secs=28.7, offset=-30.0)     # started 4 s after the answer ended
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "answered" and be.asked[-1].followup
    key2, p2 = transmission(tmp_path, secs=5.0, offset=-2.0)     # started after the window: not a follow-up
    eng.conv.update(played=now - 60, until=now - 30)
    eng.handle([p2], key2)
    assert last_rec(eng)["result"] != "answered"


def test_an_empty_clip_left_by_a_power_cut_is_made_again(make):
    eng = make()
    fn = eng.spoken_clip("filler", "Checking on that.")
    open(eng._play(fn), "wb").close()                 # 0 bytes, as after the 12-14 power cut
    assert eng.spoken_clip("filler", "Checking on that.") == fn and os.path.getsize(eng._play(fn)) > 44
    open(eng._play("ack_chirp.wav"), "wb").close()
    eng.write_sounds()
    assert os.path.getsize(eng._play("ack_chirp.wav")) > 44


def test_short_spoken_follow_up_is_answered_but_the_courtesy_beep_is_not(make, tmp_path):
    """12-14 21:04: a 1.98 s reply ("why's that?") was dropped by a 2 s length rule meant for the repeater's beep."""
    from irisrf.audio import is_beep
    rng = np.random.default_rng(1)
    t = np.arange(int(1.6 * 8000)) / 8000
    beep = (np.sin(2 * np.pi * 855 * t) * 6000).astype(np.int16)
    voice = (sum(np.sin(2 * np.pi * f * np.arange(16000) / 8000) for f in (180, 360, 720, 1100, 1900))
             * 1500 + rng.normal(0, 900, 16000)).astype(np.int16)
    assert is_beep(beep, 8000) and not is_beep(voice, 8000)
    be = FakeBackend()
    eng = make(backend=be, wake=FakeWake(hit=False))
    now = time.time()
    eng.conv.update(until=now + 20, played=now - 10)
    os.makedirs(tmp_path / "rx", exist_ok=True)
    for x, want in ((beep, "too short"), (voice, "answered")):
        key = now_key(-3.0 if want == "answered" else -5.0)
        p = str(tmp_path / "rx" / f"{key}.wav")
        write_wav(p, x)
        eng.answered.clear()
        eng.handle([p], key)
        assert last_rec(eng)["result"] == want


def test_says_sorry_when_a_checked_question_fails(make, tmp_path):
    """After "Checking on that", a failed answer ends with an apology on the air, not silence."""
    class Failing(FakeBackend):
        def ask(self, pcm8k, ctx):
            ctx.on_heard()
            ctx.on_slow()
            raise TimeoutError("no finished answer")
    eng = make(backend=Failing())
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "backend error"
    assert any(f.startswith("filler_") for f in eng.ami.played) and eng.ami.played[-1].startswith("sorry_")


def test_rescue_needs_the_name_not_a_sound_alike(make, tmp_path):
    # 12-17 09:54: "Oh, okay. I was thinking, uh, locally" was taken for "okay, Iris" by the transcript rescue
    text = "Oh, okay. I was thinking, uh, locally. So you're doing this through Echo Link or All Star?"
    be = FakeBackend(heard=text)
    eng = make(backend=be, wake=FakeWake(hit=False))
    key, p = transmission(tmp_path)
    with open(p, "rb") as f:
        wav = f.read()
    eng.handle([p], key)
    eng.rescue(key, text, wav)
    assert not be.asked and eng.ami.played == []
    assert eng.called.search("hey I was, what's the weather")       # the wake model's own check keeps the sound-alikes


@pytest.mark.parametrize("heard,secs,want", [
    # 12-18 07:51: one ham to another, about her
    ("Huh, what did I call her? I thought I said Iris. Yeah, you were right.", 10.0, "not for it"),
    # 12-18 07:55: 85 s on whether an AI belongs on the repeater
    ("You know, you've got this AI that can help you. I think Rick's the only one sour about it.", 20.0, "not for it"),
    ("so anyway I was out at the shack all morning and the antenna came down", 60.0, "not for it"),
    ("what about tomorrow?", 3.0, "answered"),
    ("oh thank you iris", 3.0, "answered"),
    ("so anyway I was out all morning, what do you think, Iris?", 60.0, "answered"),
])
def test_talk_about_her_in_a_conversation_is_not_answered(make, tmp_path, heard, secs, want):
    be = FakeBackend(heard=heard)
    eng = make(backend=be, wake=FakeWake(hit=False))
    now = time.time()
    eng.conv.update(until=now + 30, played=now - secs - 5, last=now - secs - 5)
    key, p = transmission(tmp_path, secs=secs, offset=-secs - 1)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == want and be.asked[-1].followup
    if want != "answered":
        assert "reply" not in eng.ami.played and eng.conv["until"] > now


def test_talks_about():
    from irisrf.safety import talks_about
    a = ["iris", "irus"]
    assert talks_about("Hey Iris.", a) == (True, False)
    assert talks_about("Goodbye, Iris.", a) == (True, False)
    assert talks_about("Iris, is it raining?", a) == (True, False)
    assert talks_about("Iris is pretty smart.", a) == (False, True)
    assert talks_about("I thought I said Iris.", a) == (False, True)
    assert talks_about("did you ask her about it", a) == (False, True)
    assert talks_about("Who is her husband?", a) == (False, False)


def test_old_name_and_call_it_are_not_talk_about_her():
    from irisrf.safety import talks_about
    a = ["iris", "irus"]
    assert talks_about("in the NFL draft, where was Grok Purdy drafted? What number?", a) == (False, False)
    assert talks_about("we'd trim off a bit of Massachusetts, just to call it circumcision", a) == (False, False)


def test_memory_follow_up_gets_the_callers_notes_only(make, tmp_path):
    be = FakeBackend(heard="W1ROM here, hey iris what's the weather")
    eng = make(backend=be)
    from irisrf.memory import Memory
    eng.memory = Memory(str(tmp_path / "memory.json"), conv_call=lambda: eng.conv.get("speaker") if eng.conv.get("history") else None,
                        names={"W1ROM": "Dana", "KC1NZD": "Rick"})
    eng.memory.remember("on Sebago Lake", "W1ROM remember I'm on Sebago Lake")
    eng.memory.remember("likes cruises", "KC1NZD remember I like cruises")
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert eng.conv["speaker"] == "W1ROM" and "Sebago" not in be.asked[-1].instructions   # first question: not yet
    eng.conv["played"] = time.time() - 10
    be.heard = "and how about tomorrow?"
    eng.answered.clear()
    key2, p2 = transmission(tmp_path, offset=-3.9)
    eng.handle([p2], key2)
    ins = be.asked[-1].instructions
    assert be.asked[-1].followup and "Sebago" in ins and "Their name is Dana" in ins
    assert "cruises" not in ins and "Rick" not in ins
