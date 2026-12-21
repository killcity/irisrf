"""Several wake words, the rename reminder, self-introductions, private captures and the repeater_stats tool."""

from __future__ import annotations

import json
import os
import time

import numpy as np
import pytest
from conftest import tone
from test_engine import FakeBackend, FakeWake, make, transmission  # noqa: F401  (fixtures)

from irisrf import config, prompt, safety
from irisrf.backends.llm import OpenAICompatLLM
from irisrf.functions import Tool
from irisrf.stats import last_heard, repeater_stats, stats_tool
from irisrf.wake import WakeDetector


# ---------------------------------------------------------------- config
def test_new_sections_load(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[wake]\nmodels = ["/m/hey_old.onnx", "/m/hey_iris.onnx"]\nthresholds = [0.2, 0.5]\n'
                 'phrases = ["Hey Old", "Hey Iris"]\n[assistant]\nformer_name = "Old"\nrole = "the club helper"\n'
                 '[announce]\nenabled = true\n[on_air]\nwindows = [["22:00", "02:00"]]\n[capture]\nwake = true\n'
                 '[stats]\nsay_callsigns = true\n')
    c = config.load(p)
    assert c.wake.all_models() == ["/m/hey_old.onnx", "/m/hey_iris.onnx"] and c.wake.all_phrases()[-1] == "Hey Iris"
    assert c.assistant.all_aliases()[-1] == "old" and c.announce.enabled and c.capture.wake and c.stats.say_callsigns
    assert c.on_air.windows == [["22:00", "02:00"]]
    assert config.Config().on_air.windows == [["07:00", "22:00"]] and config.Config().on_air.days == list(range(7))
    assert not config.Config().capture.wake and not config.Config().capture.demo   # private captures off by default
    assert not config.Config().stats.say_callsigns


# ---------------------------------------------------------------- wake: several models, each with its threshold
class TwoModels:
    def __init__(self, scores):
        self.scores = scores

    def reset(self):
        pass

    def predict(self, chunk):
        return dict(self.scores)


def test_scores_scaled_to_each_models_threshold():
    d = WakeDetector(["/m/hey_old.onnx", "/m/hey_iris.onnx"], threshold=0.5, thresholds=[0.2, 0.5])
    assert d.score({"hey_old": 0.2, "hey_iris": 0.1}) == pytest.approx(0.5)   # old model at its own threshold
    d._model = TwoModels({"hey_old": 0.19, "hey_iris": 0.3})
    assert d.find(np.zeros(8000 * 2, np.int16), 8000)[0] is None
    d._model = TwoModels({"hey_old": 0.25, "hey_iris": 0.0})
    assert d.find(np.zeros(8000 * 2, np.int16), 8000)[0] is not None
    d.threshold = 0.9   # the sensitivity slider still moves all of them
    assert d.find(np.zeros(8000 * 2, np.int16), 8000)[0] is None


# ---------------------------------------------------------------- goodbye / sleep aimed at the assistant
@pytest.mark.parametrize("text,bye", [("Goodbye, Iris", True), ("thanks Iris, goodbye", True),
                                      ("hey iris thanks 73", True), ("thanks a lot", False),
                                      ("see you Bob, bye", False), ("hey iris what does 73 mean", False),
                                      ("Alright. Thanks, Iris. Goodbye. WX1D, I'll be here for a few minutes on the side.", True),
                                      ("thanks Iris, 73, I'll be on the side", True),
                                      ("hey Iris, how do you say goodbye in French?", False),
                                      ("Iris, what does bye mean in ham radio", False)])
def test_bye_needs_the_name(text, bye):
    assert bool(safety.bye_regex(["iris"]).search(text)) is bye


def test_sleep_needs_the_name():
    s = safety.sleep_regex(["iris"])
    assert s.search("Iris, go to sleep") and s.search("stand by Iris") and not s.search("I didn't sleep well")


# ---------------------------------------------------------------- instructions
def test_prompt_phrases_role_former_and_stats():
    c = config.Config()
    c.wake.phrases = ["Hey Old", "Hey Iris"]
    c.assistant.role, c.assistant.former_name = "the club helper", "Old"
    text = prompt.base_instructions(c, web_search=False, stats_tool=True)
    assert '"Hey Old" or "Hey Iris"' in text and "the club helper" in text
    assert "mention the new name only if they ask" in text and "repeater_stats" in text
    assert "who is on the most" not in text          # callsigns on the air are opt-in
    c.stats.say_callsigns = True
    assert "who is on the most" in prompt.base_instructions(c, web_search=False, stats_tool=True)


def test_former_name_wakes_and_ends(make, tmp_path):  # noqa: F811
    eng = make(backend=FakeBackend(heard="hey old what's the time"))
    eng.cfg.assistant.former_name = "Old"
    eng.__init__(eng.cfg, backend=eng.backend, ami=eng.ami, wake=FakeWake(), start_threads=False)
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert eng.recs[-1]["result"] == "answered"


# ---------------------------------------------------------------- private captures
def test_captures_off_by_default(make, tmp_path):  # noqa: F811
    eng = make()
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert not os.path.exists(eng.cfg.data("wakecap")) and not os.path.exists(eng.cfg.data("demo"))


@pytest.mark.parametrize("heard,hit,label", [("hey iris what's the weather", True, "wake"),
                                             ("yes well there we go", True, "false_wake"),
                                             ("nice day", False, "near_miss")])
def test_wake_capture_labels(make, tmp_path, heard, hit, label):  # noqa: F811
    eng = make(backend=FakeBackend(heard=heard), wake=FakeWake(hit=hit, score=0.9))
    if not hit:
        eng.wake.find = lambda x, sr: (None, 0.3)
    eng.settings["wake_capture"] = True
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert os.path.exists(os.path.join(eng.cfg.data("wakecap"), label, f"{key}.wav"))
    with open(os.path.join(eng.cfg.data("wakecap"), "index.jsonl")) as f:
        row = json.loads(f.readlines()[-1])
    assert row["label"] == label and row["id"] == key


def test_rescued_call_is_captured_as_missed(make, tmp_path):  # noqa: F811
    eng = make(wake=FakeWake(hit=False))
    eng.settings["wake_capture"] = True
    key, p = transmission(tmp_path, offset=-3.0)
    eng.handle([p], key)
    with open(p, "rb") as f:
        eng.rescue(key, "this is n0call hey iris what's the weather", f.read())
    assert os.path.exists(os.path.join(eng.cfg.data("wakecap"), "missed", f"{key}.wav"))


def test_demo_capture(make, tmp_path):  # noqa: F811
    eng = make()
    eng.settings["demo_capture"] = True
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    d = eng.cfg.data("demo")
    assert os.path.exists(os.path.join(d, f"{key}-q.wav")) and os.path.exists(os.path.join(d, f"{key}-a.wav"))


# ---------------------------------------------------------------- self-introductions
def at(hh, mm, wday):
    """A local time on a weekday (Monday = 0) in the week of 2027-01-04 (a Monday)."""
    return time.mktime((2027, 1, 4 + wday, hh, mm, 0, 0, 0, -1))


def test_schedule_windows_and_overnight(make):  # noqa: F811
    eng = make()
    eng.settings.update(on_air_windows=[["08:00", "12:00"], ["22:00", "02:00"]], on_air_days=[0])
    assert eng.on_air(at(9, 0, 0)) and not eng.on_air(at(13, 0, 0))
    assert eng.on_air(at(23, 0, 0)) and eng.on_air(at(1, 0, 1))   # Monday night, after midnight
    assert not eng.on_air(at(9, 0, 1))
    assert eng.announce_in_schedule(at(9, 0, 0)) and not eng.announce_in_schedule(at(9, 0, 1))   # one schedule


def test_announce_waits_for_quiet_and_schedule(make):  # noqa: F811
    eng = make()
    eng.settings.update(announce=True, announce_every_min=30, announce_quiet_min=10,
                        announce_greeting="Welcome to the Anytown repeater!")
    now = time.time()
    eng._announce["last"] = now - 3600
    eng.recs.append({"t": now - 60, "secs_rx": 5})            # someone was on a minute ago
    assert not eng.maybe_announce(now)
    eng.recs.append({"t": now - 3600, "secs_rx": 5})
    eng.recs[:] = [r for r in eng.recs if r["t"] < now - 3000]
    assert eng.maybe_announce(now)
    assert eng.ami.played[0] == "ack_chirp" and eng.ami.played[-1] == "reply"
    assert eng.announce_text().startswith("Welcome to the Anytown repeater! I'm Iris")
    assert not eng.maybe_announce(now + 60)                    # not again before every_min


def test_play_now_skips_schedule_but_not_a_busy_frequency(make):  # noqa: F811
    eng = make()
    now = time.time()
    eng.recs.append({"t": now - 2, "secs_rx": 1})
    eng.announce_now()
    assert not eng.maybe_announce(now) and eng.announce_info()["pending"]
    assert eng.maybe_announce(now + 10) and not eng.announce_info()["pending"]


def test_announce_settings_validated(make):  # noqa: F811
    eng = make()
    eng.update_settings({"on_air_windows": [["07:30", "24:00"]], "on_air_days": [6, 0, 9]})
    assert eng.settings["on_air_windows"] == [["07:30", "24:00"]] and eng.settings["on_air_days"] == [0, 6]
    with pytest.raises(ValueError):
        eng.update_settings({"on_air_windows": [["7am", "9pm"]]})
    with pytest.raises(ValueError):
        eng.update_settings({"on_air_windows": [["09:00", "09:00"]]})
    with pytest.raises(ValueError):
        eng.update_settings({"announce_greeting": "x" * 301})


# ---------------------------------------------------------------- repeater_stats
class Calls:
    def summary(self, since):
        return {"calls": [{"call": "N0FAKE", "tx": 4, "min": 3.5}, {"call": "K0TEST", "tx": 1, "min": 0.5}],
                "checked": 5, "with_id": 5}


class Src:
    def __init__(self, recs):
        self.recs, self.tracker = recs, Calls()


def test_repeater_stats_counts_and_privacy():
    now = time.mktime(time.localtime()[:3] + (12, 0, 0, 0, 0, -1))   # today at noon: all samples on one day at any hour
    recs = [{"t": now - 3600 * h, "secs_rx": 30.0, "result": "no wake word"} for h in range(1, 6)]
    recs.append({"t": now - 600, "secs_rx": 4.0, "result": "answered", "transmitted": True,
                 "heard": "hey iris what's the weather tonight"})
    out = repeater_stats(Src(recs), "week", now=now)
    assert out["transmissions"] == 6 and out["airtime_minutes"] == pytest.approx(2.6, abs=0.05)
    assert out["question_topics"] == {"Weather": 1} and "most_heard_callsigns" not in out
    assert out["stations_heard"] == 2 and "quiet_hours" not in out and "busiest_days" not in out   # too little history
    named = repeater_stats(Src(recs), "week", say_callsigns=True, now=now)
    assert named["most_heard_callsigns"][0]["callsign"] == "N0FAKE"
    assert repeater_stats(Src([]), "today", now=now)["transmissions"] == 0


def test_last_heard_a_callsign(tmp_path):
    from irisrf.tracker import Tracker
    now = time.mktime(time.localtime()[:3] + (15, 0, 0, 0, 0, -1))
    tr = Tracker(None, str(tmp_path / "calls.jsonl"), print)
    tr.recs += [{"t": now - 86400 - 3600, "secs": 20, "speaker": "W1ROM", "calls": ["W1ROM"]},
                {"t": now - 600, "secs": 9, "speaker": "KC1HBL", "calls": ["KC1HBL", "W1ROM"]},   # only mentioned
                {"t": now - 300, "secs": 4, "speaker": "W1ROM", "calls": ["W1ROM"], "ided": False}]  # "when was W1ROM on?"
    src = type("S", (), {"tracker": tr, "recs": []})()
    out = last_heard(src, "w 1 r o m", now=now)
    assert out["callsign"] == "W1ROM" and out["last_on_air"] == "yesterday at 2:00 PM"   # its own ID, not the mention
    assert last_heard(src, "N0FAKE", now=now)["not_heard"]
    tool = stats_tool(src, say_callsigns=True)
    assert "callsign" in tool.parameters["properties"] and tool.run({"callsign": "KC1HBL"})["last_on_air"]
    assert "callsign" not in stats_tool(src).parameters["properties"]     # callsigns not allowed: no lookup


def test_engine_offers_the_stats_tool(make):  # noqa: F811
    eng = make()
    names = [t.name for t in eng.backend.extra_tools]
    assert names == ["repeater_stats", "note_feedback", "band_conditions", "satellite_passes", "pota_spots",
                     "net_checkins"]
    assert eng.backend.extra_tools[0].run({"period": "today"})["period"] == "today"


def test_openai_compat_runs_an_extra_tool(http):
    calls = []

    def chat(body, headers):
        calls.append(json.loads(body))
        if len(calls) == 1:
            return 200, "application/json", {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "repeater_stats", "arguments": "{\"period\": \"week\"}"}}]}}]}
        return 200, "application/json", {"choices": [{"message": {"role": "assistant", "content": "Busiest at 7 pm."}}]}
    http.routes[("POST", "/v1/chat/completions")] = chat
    tool = Tool("repeater_stats", "stats", {"type": "object", "properties": {}}, lambda a: {"busiest_hours": ["7 pm"]})
    assert OpenAICompatLLM(http.url + "/v1", "m").chat("sys", "when is it busy", tools=[tool]) == "Busiest at 7 pm."
    assert [t["function"]["name"] for t in calls[0]["tools"]] == ["lookup_callsign", "repeater_stats"]
    assert json.loads(calls[1]["messages"][-1]["content"]) == {"busiest_hours": ["7 pm"]}


def test_realtime_session_lists_extra_tools():
    from irisrf.backends.realtime import XaiRealtime
    b = XaiRealtime("ws://x", "k", "ara", speaker=None)
    b.extra_tools = [Tool("repeater_stats", "stats", {"type": "object", "properties": {}}, lambda a: {})]
    assert [t.get("name") for t in b.session("hi")["tools"]] == ["lookup_callsign", "repeater_stats"]
    b.close()


def test_tone_helper_still_works():
    assert len(tone(0.5)) == 4000


# ---------------------------------------------------------------- the repeater's Morse ID
def _noisy(x, level=0.01, seed=1):
    x = x / 32768.0 if np.issubdtype(np.asarray(x).dtype, np.integer) else x
    return x + np.random.default_rng(seed).normal(0, level, len(x))


def _speechlike(secs=6.0, sr=8000, seed=2):
    """Voiced syllables: a harmonic sound whose pitch wanders, with formant-ish weights, between short gaps."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(secs * sr)) / sr
    f0 = 120 + 40 * np.sin(2 * np.pi * 0.7 * t) + 25 * np.sin(2 * np.pi * 3.1 * t)
    ph = 2 * np.pi * np.cumsum(f0) / sr
    weights = [1, .8, .9, 1.2, .7, .5, .6, .4, .3, .25, .2, .15]
    y = sum(w * np.sin((h + 1) * ph + rng.uniform(0, 6)) for h, w in enumerate(weights))
    env = (np.sin(2 * np.pi * 3.5 * t) > -0.3).astype(float)
    return 0.05 * y * env


def test_morse_id_is_recognised_and_people_are_not():
    from irisrf.audio import is_cw_id, morse
    for wpm, hz in ((15, 700), (20, 700), (22, 1000), (25, 500)):
        assert is_cw_id(_noisy(morse("W1RKZ", wpm=wpm, tone=hz, amp=0.3)), 8000), (wpm, hz)
    ident = morse("W1RKZ", wpm=18, tone=700, amp=0.3)
    assert ident.dtype == np.int16
    assert is_cw_id(ident, 8000)                                    # int16 samples, as read_wav gives them
    burst = _noisy(morse("W1RKZ", wpm=18, tone=700, amp=0.1))
    burst[:400] += np.random.default_rng(3).normal(0, 0.4, 400)    # a squelch burst louder than the ID
    assert is_cw_id(burst, 8000)
    speech = _speechlike()
    assert not is_cw_id(speech, 8000)
    cw = morse("W1RKZ", wpm=18, tone=700, amp=0.15) / 32768.0
    over = speech[: len(cw)] + cw                                   # someone talking over the ID: a person
    assert not is_cw_id(over, 8000)
    assert not is_cw_id(_noisy(np.zeros(8000 * 5), 0.02), 8000)    # hiss
    assert not is_cw_id(_noisy(tone(5.0)), 8000)                            # one long unkeyed tone isn't Morse
    assert not is_cw_id(morse("E", wpm=20, tone=700), 8000)         # too short to tell


def test_repeater_id_is_logged_and_does_not_end_a_quiet_spell(make, tmp_path):  # noqa: F811
    from irisrf import archive
    from irisrf.audio import morse, write_wav
    eng = make()
    key = time.strftime("%Y%m%d%H%M%S", time.gmtime()) + "00"
    p = str(tmp_path / f"{key}.wav")
    write_wav(p, _noisy(morse("W1RKZ", wpm=18, tone=700, amp=0.3)) * 32767)
    eng.handle([p], key)
    assert eng.recs[-1]["result"] == "repeater ID" and eng.recs[-1]["machine"]
    assert not eng.backend.calls if hasattr(eng.backend, "calls") else True

    eng.settings.update(announce=True, announce_every_min=30, announce_quiet_min=10)
    now = archive.key_time(key) + 30
    eng._announce["last"] = now - 3600
    eng.recs[:] = [{"t": now - 3600, "secs_rx": 5}, eng.recs[-1]]   # a person an hour ago, the ID just now
    eng.settings.update(on_air_windows=[["00:00", "24:00"]], on_air_days=list(range(7)))
    assert eng.maybe_announce(now)                                  # the ID alone doesn't break the quiet


# ---------------------------------------------------------------- requests left on the air
def test_feedback_box_notes_limits_and_updates(tmp_path):
    from irisrf import functions
    from irisrf.feedback import FeedbackBox
    logged = []
    box = FeedbackBox(str(tmp_path / "feedback.jsonl"), max_per_day=3, current=lambda: "2026121419410670",
                      log=lambda *a: logged.append(" ".join(map(str, a))))
    r = functions.call(box.tool(), '{"text": "Give the weather in Celsius too", "callsign": "kc1 ruj"}')
    assert r["saved"] and "don't promise" in r["note"]
    item = box.listing()[0]
    assert item["text"] == "Give the weather in Celsius too" and item["callsign"] == "KC1 RUJ"
    assert item["transmission"] == "2026121419410670" and item["status"] == "open" and "request noted" in logged[0]
    assert functions.call(box.tool(), {"text": "   "}) == {"error": "nothing to note"}
    assert len(box.add("x" * 2000)["note"]) and len(box.listing()[0]["text"]) == 500
    box.add("third")
    assert "full for today" in box.add("fourth")["error"]                      # at most max_per_day a day
    assert "saved" in box.add("next day", now=time.time() + 2 * 86400)
    assert box.update(item["id"], status="done") and [i for i in box.listing() if i["id"] == item["id"]][0]["status"] == "done"
    assert box.update(item["id"], delete=True) and all(i["id"] != item["id"] for i in box.listing())
    assert not box.update("nope", status="done")


def test_feedback_tool_is_offered_and_explained(make):  # noqa: F811
    eng = make()
    assert any(t.name == "note_feedback" for t in eng.backend.extra_tools)
    assert "note_feedback" in eng._base and "Don't promise a fix" in eng._base
    c = config.Config()
    c.feedback.enabled = False
    assert "note_feedback" not in prompt.base_instructions(c, web_search=False)


def test_location_from_the_settings_changes_the_instructions(make, tmp_path):  # noqa: F811
    eng = make()
    eng.update_settings({"location": "  Falmouth,\n Maine "})
    assert eng.settings["location"] == "Falmouth, Maine"
    assert "The station is in Falmouth, Maine." in eng.instructions()
    eng.update_settings({"location": ""})
    assert "The station is in" not in eng.instructions()
    with pytest.raises(ValueError):
        eng.update_settings({"location": "x" * 81})


def test_thinking_bleeps_rotate_while_the_answer_is_made(make, tmp_path):  # noqa: F811
    from irisrf import sounds
    a, b = sounds.thinking(0), sounds.thinking(1)
    assert len(a) == 8000 and a.dtype == np.int16 and not np.array_equal(a, b)
    assert np.array_equal(a, sounds.thinking(0)) and 0.3 < np.abs(a).max() / 32767 <= 0.36   # quieter than chirps
    eng = make()
    assert all(os.path.exists(eng._play(f"thinking{i}.wav")) for i in range(sounds.THINKING_VARIANTS))
    eng.settings["thinking"] = True
    eng.cfg.limits.hold_max_s = 0.5
    eng._hold.update(active=True, end=0.0)
    eng._keeper()
    assert eng.ami.played[:2] == ["thinking0", "thinking1"]
    eng.ami.played.clear()
    eng.update_settings({"thinking": False})
    eng._hold.update(active=True, end=0.0)
    eng._keeper()
    assert eng.ami.played[0] == "hold"


def test_site_weather_sentence_and_announcement(make, http):  # noqa: F811
    from irisrf import weather
    p = {"name": "Tonight", "isDaytime": False, "temperature": 46, "temperatureUnit": "F", "windSpeed": "0 to 5 mph",
         "windDirection": "W", "shortForecast": "Areas Of Fog then Light Rain"}
    assert weather.sentence(p, "Blackstrap Hill") == \
        "Weather on Blackstrap Hill tonight: areas of fog then light rain, low near 46, light west wind."
    d = dict(p, name="Wednesday", isDaytime=True, temperature=54, windSpeed="5 to 20 mph", windDirection="NW")
    assert weather.sentence(d, "", "celsius") == \
        "Weather at the repeater wednesday: areas of fog then light rain, high near 12, northwest wind 5 to 20 miles per hour."
    assert weather.parse_coords("43.745, -70.322") == (43.745, -70.322) and weather.parse_coords("Falmouth") is None
    import json as _j
    calls = []
    http.routes[("GET", "/points/43.7450,-70.3220")] = lambda b, h: (calls.append(1) or 200, "application/json",
        _j.dumps({"properties": {"forecast": http.url + "/fc"}}).encode())
    http.routes[("GET", "/fc")] = lambda b, h: (200, "application/json", _j.dumps({"properties": {"periods": [p]}}).encode())
    sw = weather.SiteWeather((43.745, -70.322), "Blackstrap Hill", api=http.url)
    assert sw.line(1000).startswith("Weather on Blackstrap Hill tonight") and sw.line(1100) and len(calls) == 1
    eng = make()
    eng.site_weather = sw
    eng.settings["announce_weather"] = True
    assert eng.announce_text().endswith("light west wind.")
    eng.settings["announce_weather"] = False
    assert "Weather" not in eng.announce_text()
    dead = weather.SiteWeather((43.745, -70.322), api="http://127.0.0.1:9", timeout=0.5)
    assert dead.line() == ""          # no forecast: the introduction just goes without it


# ---------------------------------------------------------------- chiming in
def chime_setup(make, tmp_path, text="Sunny, 28 degrees at Blackstrap.", **on):  # noqa: F811
    eng = make(backend=FakeBackend(heard="I wonder how cold it is on Blackstrap right now?", text=text))
    eng.settings.update({"chime_" + k: v for k, v in on.items()})
    key, p = transmission(tmp_path)
    with open(p, "rb") as f:
        wav = f.read()
    return eng, key, wav


def test_chime_off_by_default(make, tmp_path):  # noqa: F811
    eng, key, wav = chime_setup(make, tmp_path)
    eng.maybe_chime(key, "I wonder how cold it is on Blackstrap right now?", wav, wait=False)
    assert not eng.backend.asked and eng.ami.played == []


def test_chime_kinds(make, tmp_path):  # noqa: F811
    eng, _, _ = chime_setup(make, tmp_path, questions=True, corrections=True, mentions=True)
    assert eng.chime_kind("I wonder how much snow Rangeley got") == "questions"
    assert eng.chime_kind("we now have an AI on the repeater") == "mentions"
    assert eng.chime_kind("I think Iris is pretty neat") == "mentions"
    assert eng.chime_kind("the two meter band goes up to 150 megahertz you know") == "corrections"
    assert eng.chime_kind("yeah, roger that, sounds good") is None
    assert eng.chime_kind("hey Iris what's the weather") == "questions"   # called: not a mention (the rescue has it)
    eng.settings.update(chime_questions=False, chime_corrections=False)
    assert eng.chime_kind("I wonder how much snow Rangeley got") is None


def test_chime_in_on_an_open_question(make, tmp_path):  # noqa: F811
    eng, key, wav = chime_setup(make, tmp_path, questions=True)
    eng.maybe_chime(key, "I wonder how cold it is on Blackstrap right now?", wav, wait=False)
    r = eng.recs[-1]
    assert r["result"] == "chimed in" and r["chime"] == "questions" and eng.ami.played[-1] == "reply"
    assert "NOBODY CALLED YOU" in eng.backend.asked[-1].instructions
    assert eng.conv["until"] == 0.0                      # no conversation mode afterwards
    n = len(eng.backend.asked)
    eng._chime["checked"] = 0.0
    eng.maybe_chime(key, "I wonder how cold it is on Blackstrap right now?", wav, wait=False)
    assert len(eng.backend.asked) == n                   # at most one chime-in per gap


def test_chime_quiet_when_someone_answers_first(make, tmp_path):  # noqa: F811
    eng, key, wav = chime_setup(make, tmp_path, questions=True)
    eng._last_rx = time.time()                           # another station keyed up after the question
    eng.maybe_chime(key, "I wonder how cold it is on Blackstrap right now?", wav, wait=False)
    assert not eng.backend.asked and eng.ami.played == []


def test_chime_skip_and_guard(make, tmp_path):  # noqa: F811
    eng, key, wav = chime_setup(make, tmp_path, text="SKIP", questions=True)
    eng.maybe_chime(key, "I wonder how cold it is on Blackstrap right now?", wav, wait=False)
    assert eng.backend.asked and eng.ami.played == [] and eng._chime["last"] == 0.0
    eng, key, wav = chime_setup(make, tmp_path, questions=True)
    eng.cfg.guard.windows = [["00:00", "24:00"]]          # overnight: never
    eng.maybe_chime(key, "I wonder how cold it is on Blackstrap right now?", wav, wait=False)
    assert not eng.backend.asked


def test_chime_settings_from_the_page(make):  # noqa: F811
    eng = make()
    eng.update_settings({"chime_questions": True, "chime_mentions": False, "chime_gap_min": 5})
    assert eng.settings["chime_questions"] is True and eng.settings["chime_gap_min"] == 15
    from irisrf.web.page import PAGE
    for k in ("chime_questions", "chime_corrections", "chime_mentions", "chime_gap_min"):
        assert f'id="{k}"' in PAGE


# ---------------------------------------------------------------- the talking clock
class FakeSiteWeather:
    place = "Blackstrap Hill"

    def __init__(self, obs=None, alerts=()):
        self.obs, self._alerts = obs, list(alerts)

    def current(self):
        return self.obs

    def alerts(self):
        return self._alerts

    def line(self):
        return ""


def test_clock_text_friendly_and_terse(make):  # noqa: F811
    eng = make()
    eng.site_weather = FakeSiteWeather({"temp": 28, "sky": "clear", "wind": "west wind 8 miles per hour"},
                                       ["Winter Storm Warning"])
    t = time.mktime((2026, 12, 17, 10, 0, 0, 0, 0, -1))
    assert eng.clock_text(t) == ("Good morning! It's ten o'clock in the morning. On Blackstrap Hill it's 28 degrees and "
                                 "clear, with a west wind at 8 miles per hour. A Winter Storm Warning is in effect.")
    eng.settings["clock_style"] = "terse"
    assert eng.clock_text(t + 240).startswith("The time is 10:04 AM. Blackstrap Hill: 28 degrees, clear, west wind 8")
    eng.site_weather = FakeSiteWeather(None)
    assert eng.clock_text(time.mktime((2026, 12, 17, 15, 0, 0, 0, 0, -1))) == "The time is 3 PM."
    eng.settings["clock_style"] = "friendly"
    eng.site_weather = FakeSiteWeather({"temp": 20, "wind": "calm"})
    assert eng.clock_text(time.mktime((2026, 12, 17, 12, 0, 0, 0, 0, -1))) == \
        "Good afternoon! It's noon. On Blackstrap Hill it's 20 degrees, and the wind is calm."


def test_clock_plays_once_an_hour_when_quiet(make):  # noqa: F811
    eng = make()
    eng.site_weather = FakeSiteWeather({"temp": 28, "sky": "clear"})
    eng.settings.update(clock=True, clock_windows=[["00:00", "24:00"]])
    top = time.mktime(time.localtime()[:4] + (2, 0, 0, 0, -1))      # two minutes past this hour
    eng._clock["hour"] = ""
    assert eng.maybe_clock(top, wait=False) and eng.ami.played[-1] == "reply"
    assert not eng.maybe_clock(top + 60, wait=False)                  # once an hour
    eng._clock["hour"] = ""
    late = time.mktime(time.localtime()[:4] + (30, 0, 0, 0, -1))
    assert not eng.maybe_clock(late, wait=False)                      # too late in the hour: skipped
    assert eng._clock["hour"] == time.strftime("%Y%m%d%H", time.localtime(late))


def test_clock_waits_for_quiet_and_respects_switch_and_hours(make):  # noqa: F811
    eng = make()
    eng.site_weather = FakeSiteWeather(None)
    top = time.mktime(time.localtime()[:4] + (1, 0, 0, 0, -1))
    eng._clock["hour"] = ""
    assert not eng.maybe_clock(top, wait=False)                       # off by default
    eng.settings.update(clock=True, clock_windows=[["00:00", "24:00"]])
    eng.recs.append({"t": top - 20, "secs_rx": 5})                    # someone was just talking
    assert not eng.maybe_clock(top, wait=False)
    eng.recs.append({"t": top - 20, "secs_rx": 5, "machine": True})   # the Morse ID doesn't count
    eng.recs[-2]["t"] = top - 300
    assert eng.maybe_clock(top, wait=False)
    h = time.localtime(top).tm_hour
    eng._clock["hour"] = ""
    eng.settings["clock_windows"] = [[f"{(h + 1) % 24:02d}:00", f"{(h + 2) % 24:02d}:00"]]
    assert not eng.maybe_clock(top, wait=False)                       # outside its hours
    eng.clock_now()
    eng.conv["played"] = 0.0                                          # (the play above, in real time)
    assert eng.maybe_clock(top, wait=False)                           # "play now" works any time


def test_clock_settings_and_page(make):  # noqa: F811
    eng = make()
    eng.update_settings({"clock": True, "clock_style": "terse", "clock_windows": [["08:00", "20:00"]]})
    assert eng.settings["clock"] is True and eng.settings["clock_style"] == "terse"
    from irisrf.web.page import PAGE
    for k in ("clock", "clock_style", "clock_from", "clock_until", "clock_play"):
        assert f'id="{k}"' in PAGE


def test_observation_parts():
    from irisrf.weather import observation
    p = {"temperature": {"value": -2.2}, "textDescription": "Clear", "windSpeed": {"value": 12.9},
         "windDirection": {"value": 270}}
    assert observation(p) == {"temp": 28, "sky": "clear", "wind": "west wind 8 miles per hour"}
    assert observation({"windSpeed": {"value": 2}})["wind"] == "calm"


def test_announce_at_set_times_once_each(make):  # noqa: F811
    """12-19: three a day at set times, in the operator's own short words."""
    eng = make()
    eng.settings.update(announce=True, announce_quiet_min=10, announce_times=["07:30", "12:00", "18:00"],
                        announce_text="This is the repeater bot. To ask a question, key up and say {phrase}, then your question.",
                        on_air_windows=[["00:00", "24:00"]])
    lt = time.localtime()
    at = lambda h, m: time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, m, 0, 0, 0, -1))  # noqa: E731
    eng._announce["last"] = at(7, 0)
    eng.recs[:] = []
    assert not eng.maybe_announce(at(7, 29))                 # before the time
    assert eng.maybe_announce(at(7, 31))                     # at it
    eng.conv["played"] = 0.0                                 # the play stamps the real clock; this test runs on its own
    assert not eng.maybe_announce(at(8, 30))                 # once per time
    eng.recs.append({"t": at(11, 59), "secs_rx": 600})       # busy from noon until 12:09
    assert not eng.maybe_announce(at(12, 15))
    assert eng.maybe_announce(at(12, 30))                    # late, after the quiet spell
    eng.conv["played"] = 0.0
    assert not eng.maybe_announce(at(13, 45))
    eng._announce["last"] = at(16, 0)
    assert not eng.maybe_announce(at(19, 45))                # more than 90 min late: skipped
    phrase = eng.cfg.wake.all_phrases()[-1]
    assert eng.announce_text() == f"This is the repeater bot. To ask a question, key up and say {phrase}, then your question."


def test_announce_times_and_text_validated(make):  # noqa: F811
    eng = make()
    eng.update_settings({"announce_times": ["18:00", "07:30", "07:30"], "announce_text": "  Hi.  "})
    assert eng.settings["announce_times"] == ["07:30", "18:00"] and eng.settings["announce_text"] == "Hi."
    with pytest.raises(ValueError):
        eng.update_settings({"announce_times": ["7:30am"]})
    eng.update_settings({"announce_text": ""})
    assert eng.announce_text().startswith("I'm Iris")   # back to the built introduction
