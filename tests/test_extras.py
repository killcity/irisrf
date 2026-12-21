"""Extras, jammer watch, holiday sound (extras.py, jammer.py, sounds.py)."""
import time

import numpy as np

from irisrf import sounds
from irisrf.extras import Extras, compass, spoken_version
from irisrf.jammer import JamWatch, analyse, classify

SR = 8000


def beep(f=860, s=0.2):
    t = np.arange(int(s * SR)) / SR
    return 1200 * np.sin(2 * np.pi * f * t)


def courtesy():
    return np.concatenate([beep(), np.zeros(int(0.05 * SR)), beep()])


def speech(s):
    rng = np.random.default_rng(1)
    t = np.arange(int(s * SR)) / SR
    return 4000 * np.sin(2 * np.pi * (150 + 80 * np.sin(2 * np.pi * 3 * t)) * t) + 1500 * rng.standard_normal(len(t))


def test_dead_key_and_cut_ins(tmp_path):
    quiet = 100 * np.random.default_rng(2).standard_normal(int(2.0 * SR))
    dead = np.concatenate([quiet, courtesy(), np.zeros(int(0.5 * SR))])
    a = analyse(dead, SR)
    assert classify(a)[0] == "dead key" and len(a["tones"]) == 1
    talk = np.concatenate([speech(3), courtesy(), speech(3), courtesy(), speech(3), courtesy(), speech(6), courtesy()])
    k, cut = classify(analyse(talk, SR))
    assert k == "cut-ins" and cut == 3
    normal = np.concatenate([speech(8), courtesy(), np.zeros(int(0.3 * SR))])
    assert classify(analyse(normal, SR))[0] is None
    j = JamWatch(str(tmp_path))
    assert j.check("20261221010947", time.time(), dead, SR) is not None
    s = j.summary()
    assert s["today"]["dead"] == 1 and s["episodes"][0]["dead"] == 1 and len(s["days"]) == 14


class FakeEngine:
    def __init__(self, tmp_path, on=()):
        from irisrf.config import Config
        self.cfg = Config()
        self.cfg.data_dir = str(tmp_path)
        self.cfg.station.coords = "43.70,-70.33"
        self.settings = {k: (k in on) for k in ("band_tool", "sat_tool", "spots_tool", "net_helper", "briefing",
                                                 "announce_updates", "holiday")}
        self.tracker = None
        self.logged = []

    def log(self, *a):
        self.logged.append(" ".join(map(str, a)))


def test_off_tools_say_so_and_helpers(tmp_path):
    x = Extras(FakeEngine(tmp_path))
    for f in (x.band, x.sat_passes, x.spots, x.checkins):
        assert "switched off" in f({})["note"]
    assert compass(0) == "north" and compass(225) == "southwest" and spoken_version("0.1.44") == "0 point 1 point 44"
    t = Extras.alert_text({"event": "Winter Storm Warning", "areaDesc": "York; Cumberland",
                           "instruction": "Travel could be very difficult. More text."})
    assert t.startswith("Weather alert from the National Weather Service: Winter Storm Warning for York, Cumberland")
    assert "Travel could be very difficult." in t and "More text" not in t


def test_update_announced_once(tmp_path, monkeypatch):
    from irisrf import __version__, extras
    monkeypatch.setitem(extras.WHATS_NEW, __version__, "Something new.")
    e = FakeEngine(tmp_path, on=("announce_updates",))
    (tmp_path / "version.txt").write_text("0.0.1")
    x = Extras(e)
    x.announce_update()
    assert x._queue and "updated to version" in x._queue[0][1]
    x._queue.clear()
    x.announce_update()
    assert not x._queue
    monkeypatch.delitem(extras.WHATS_NEW, __version__)
    (tmp_path / "version.txt").write_text("0.0.1")
    x.announce_update()
    assert not x._queue                                  # nothing to say on the air: quiet


def test_jingle_sound():
    y = sounds.make("jingle")
    assert 3 < len(y) / SR < 5 and "jingle" in sounds.ids()


def test_jam_warning_at_most_every_two_hours(tmp_path):
    e = FakeEngine(tmp_path)
    x = Extras(e)
    x.jam_detected(now=1000.0)
    assert not x._queue                                   # switched off
    e.settings["jam_warning"] = True
    x.jam_detected(now=1000.0)
    x.jam_detected(now=1500.0)
    assert [w for w, _ in x._queue] == ["jammer warning"] and "direction finding is being set up" in x._queue[0][1]
    x._queue.clear()
    x.jam_detected(now=1000.0 + 7300)
    assert x._queue


def test_jam_history_and_csv(tmp_path):
    j = JamWatch(str(tmp_path))
    quiet = 100 * np.random.default_rng(2).standard_normal(int(2.0 * SR))
    dead = np.concatenate([quiet, courtesy(), np.zeros(int(0.5 * SR))])
    now = time.time()
    j.check("a1", now - 3 * 86400, dead, SR)
    j.check("a2", now, dead, SR)
    h = j.history(now)
    assert len(h["days"]) in (4, 5) and h["days"][0]["dead"] == 1 and h["days"][-1]["dead"] == 1
    assert sum(h["hours"]) == 2 and h["total"]["flags"] == 2
    csv = j.csv().splitlines()
    assert csv[0].startswith("time,kind") and len(csv) == 3 and "dead key" in csv[1]


def test_repeater_tail_and_own_transmission_not_flagged(tmp_path):
    j = JamWatch(str(tmp_path))
    talk = np.concatenate([speech(8), courtesy(), np.zeros(int(0.3 * SR))])
    assert j.check("t1", 1000.0, talk, SR) is None
    tail = np.concatenate([100 * np.random.default_rng(3).standard_normal(int(0.5 * SR)), courtesy(),
                           np.zeros(int(0.6 * SR))])
    assert j.check("t2", 1000.0 + len(talk) / SR + 0.3, tail, SR) is None      # the repeater's tail
    j.note_tx([("TXKEY", 2000.0), ("TXUNKEY", 2004.0)])
    dead = np.concatenate([100 * np.random.default_rng(2).standard_normal(int(2.0 * SR)), courtesy(),
                           np.zeros(int(0.5 * SR))])
    assert j.check("t3", 2000.1, dead, SR) is None                              # our own transmission
    assert j.check("t4", 2100.0, dead, SR)["kind"] == "dead key"


def test_cut_off_mid_word_before_a_key_up(tmp_path):
    j = JamWatch(str(tmp_path))
    talk = speech(10)                                                           # to the last frame, no tone
    assert j.check("c1", 1000.0, talk, SR) is None
    dead = np.concatenate([100 * np.random.default_rng(2).standard_normal(int(2.0 * SR)), courtesy(),
                           np.zeros(int(0.5 * SR))])
    r = j.check("c2", 1000.0 + 10 + 2.0, dead, SR)
    assert r["kind"] == "dead key"
    recs = j.records()
    assert [x["kind"] for x in recs] == ["cut off", "dead key"] and recs[0]["followed_by"] == "c2"
    assert j.summary()["today"]["off"] in (0, 1)                                # (day boundary in the fake times)


def test_cut_off_by_dead_carrier_and_repeats(tmp_path):
    j = JamWatch(str(tmp_path))
    silenced = np.concatenate([speech(5), np.zeros(int(3.0 * SR)), courtesy(), np.zeros(int(0.3 * SR))])
    assert "cut off" in j.check("d1", 1000.0, silenced, SR)["kind"]
    beeps = np.concatenate([np.concatenate([beep(), np.zeros(int(0.5 * SR))]) for _ in range(8)])
    a = j.check("r1", 2000.0, beeps, SR)
    b = j.check("r2", 3000.0, beeps, SR)
    assert a and b and "repeat_of" not in a and b["repeat_of"] == "r1"


def test_mark_keeps_recent_recordings(tmp_path):
    arch = tmp_path / "rx"
    arch.mkdir()
    (arch / "a.wav").write_bytes(b"RIFF")
    j = JamWatch(str(tmp_path / "data"))
    os_ = __import__("os")
    os_.makedirs(j.clips, exist_ok=True)
    r = j.mark(str(arch), "W1ABC")
    assert r["files"] == 1 and j.records()[-1]["kind"] == "marked by an operator"
    assert j.history()["total"]["off"] == 1
