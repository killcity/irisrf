"""The IrisRF engine: watches the node's recordings, decides what to answer, and plays answers on the radio.

For each finished transmission (archive.received):
  1. on-device wake check (wake.py); every transmission is also queued for the background transcript (tracker.py)
  2. no wake word: done (unless conversation mode is open, or the transcript rescue catches the name later)
  3. the WHOLE transmission (wake phrase included) goes to the backend; its transcript must contain the assistant's
     name (CALLED) before anything is transmitted. The on-device model alone has scored 0.99 on unrelated speech.
  4. once the name is confirmed: the chirp, then silent hold clips keep the node keyed until the answer is ready;
     "Checking on that." if the answer takes longer than limits.slow_s
  5. filters on question and answer (safety.py), rate limit, length limit (cut at a pause), soft limiter
  6. answer + station ID (voice or CW) after every answer, via AMI ``rpt localplay``

Each transmission is answered at most once (``_answering``), whichever path (wake word or rescue) gets there first.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
import wave
from collections.abc import Callable

import numpy as np

from . import archive, prompt, safety, sounds
from .ami import Ami
from .audio import (
    RATE,
    cut_at_pause,
    is_beep,
    is_cw_id,
    louder,
    morse,
    read_wav,
    resample,
    spell_out,
    wav_bytes,
    write_wav,
)
from .backends import AskContext, Backend, make_backend, make_transcriber
from .config import Config, secret
from .tracker import Tracker, Verifier, _one_off, find_calls, sound_alikes

HOLD_S = 1.0          # length of each silent hold clip
LOG_MAX_BYTES = 5_000_000

TOPICS = [("Weather", r"weather|temperature|rain|snow|forecast|wind|storm|cold|warm|sunny|cloud"),
          ("News", r"news|story|happen|today'?s|headline|police|fire|town|city|election"),
          ("Sports", r"football|baseball|hockey|basketball|soccer|game|score|playoffs?|quarterback|team"),
          ("Ham radio", r"repeater|antenna|dipole|band|meter|megahertz|frequency|call ?sign|ham|radio|swr|propagation|"
                        r"solar|hf|vhf|uhf|net"),
          ("Time & date", r"\btime\b|sunset|sunrise|date|day is"),
          ("Fun", r"joke|funny|story about you|riddle"),
          ("Testing", r"test|hear me|there\?|are you there|still there|radio check")]

SETTING_LIMITS = {"tx_gain": (1.0, 2.5), "threshold": (0.05, 0.95), "context_s": (0, 900), "follow_s": (0, 60),
                  "rate_max": (1, 20), "max_reply_s": (10, 60), "announce_every_min": (15, 720),
                  "announce_quiet_min": (3, 60), "chime_gap_min": (15, 480)}
BOOL_SETTINGS = ("enabled", "ack", "thinking", "announce", "announce_weather", "demo_capture", "wake_capture",
                 "chime_questions", "chime_corrections", "chime_mentions", "clock",
                 "wx_alerts", "band_tool", "sat_tool", "sat_headsup", "spots_tool", "net_helper", "briefing",
                 "jam_watch", "announce_updates", "holiday", "jam_warning", "kraken")
CHIME_KINDS = ("questions", "corrections", "mentions")
HHMM = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
CALLSIGN = re.compile(r"[A-Z0-9]{1,3}\d[A-Z0-9]{0,4}[A-Z](/[A-Z0-9]{1,4})?")
KEY_SETTINGS = {"xai_mgmt_key": "xai", "openai_admin_key": "openai", "anthropic_admin_key": "anthropic"}
WAKECAP_LABELS = ("wake", "missed", "false_wake", "near_miss", "unverified")


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "_", s.lower())[:40]


ANNOUNCE_LATE_S = 90 * 60   # a set-time introduction waits this long at most for a quiet spell, then it's skipped


def last_slot(times, now: float) -> float | None:
    """The latest of today's (or yesterday's) local "HH:MM" times at or before ``now``, as a timestamp."""
    lt = time.localtime(now)
    best = None
    for day in (0, -1):
        for x in times:
            t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + day, int(x[:2]), int(x[3:]), 0, 0, 0, -1))
            if t <= now and (best is None or t > best):
                best = t
    return best


def window_end(windows, days, now: float) -> float | None:
    """When the time window that ``now`` is in ends (a timestamp), or None outside them all. Windows are local
    "HH:MM" pairs and may run past midnight (the early-morning part belongs to the day it started); "24:00" is
    midnight at the end of the day."""
    lt = time.localtime(now)
    m = lt.tm_hour * 60 + lt.tm_min
    midnight = time.mktime(lt[:3] + (0, 0, 0, 0, 0, -1))
    nxt = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1, 0, 0, 0, 0, 0, -1))
    for a, b in windows or []:
        s0, e0 = int(a[:2]) * 60 + int(a[3:]), int(b[:2]) * 60 + int(b[3:])
        if s0 < e0 and s0 <= m < e0 and lt.tm_wday in days:
            return midnight + e0 * 60 if e0 < 1440 else nxt
        if s0 > e0 and m >= s0 and lt.tm_wday in days:
            return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1, e0 // 60, e0 % 60, 0, 0, 0, -1))
        if s0 > e0 and m < e0 and (lt.tm_wday - 1) % 7 in days:
            return midnight + e0 * 60
    return None


def spoken_time(hhmm: str) -> str:
    """ "22:00" -> "ten at night", "07:30" -> "seven 30 in the morning", "00:00" -> "midnight"."""
    h, m = int(hhmm[:2]) % 24, int(hhmm[3:])
    if (h, m) == (0, 0):
        return "midnight"
    if (h, m) == (12, 0):
        return "noon"
    words = ["twelve", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven"]
    part = "in the morning" if h < 12 else "in the afternoon" if h < 17 else "in the evening" if h < 21 else "at night"
    mins = "" if m == 0 else f" oh {m}" if m < 10 else f" {m}"
    return f"{words[h % 12]}{mins} {part}"


class Engine:
    def __init__(self, cfg: Config, backend: Backend | None = None, ami: Ami | None = None, wake=None,
                 transcriber=None, start_threads: bool = True):
        self.cfg = cfg
        os.makedirs(cfg.data_dir, exist_ok=True)
        os.makedirs(cfg.node.play_dir, exist_ok=True)
        self.events: list[str] = []
        self.backend = backend if backend is not None else make_backend(cfg, self.log)
        if ami is None:
            ami = Ami(cfg.ami.host, cfg.ami.port, cfg.ami.user, secret(cfg.ami, "secret"))
        self.ami = ami
        if wake is None and cfg.wake.all_models():
            from .wake import WakeDetector, ensure_feature_models
            w = cfg.wake
            mel, emb = w.melspec_model, w.embedding_model
            if not (mel and emb):
                mel, emb = ensure_feature_models(cfg.data("models"), log=self.log)
            wake = WakeDetector(w.all_models(), w.threshold, w.window_s, w.ncpu, mel, emb, thresholds=w.thresholds)
        self.wake = wake
        self.stream = None
        if wake is not None and getattr(wake, "model_paths", None) and cfg.wake.stream:
            from .wake import WakeDetector
            from .wake_stream import LEAD_S, WakeStream

            def stream_model():   # its own model: the end-of-transmission scans keep theirs
                d = WakeDetector(wake.model_paths, wake.base_threshold, wake.window_s, 1, wake.melspec_model,
                                 wake.embedding_model)
                d._load()
                return d._model
            self.stream = WakeStream(cfg.node.archive_dir, stream_model, wake.score, lambda: wake.threshold,
                                     skip_s=wake.window_s - LEAD_S, merge_gap=cfg.node.merge_gap_s, log=self.log)
        names = cfg.assistant.all_aliases()
        self.names = list(cfg.assistant.aliases)   # her name now: "was Grok Purdy drafted" is a question, not talk about her
        self.called = safety.called_regex(names)
        # the transcript rescue (the wake model heard nothing): the name as spelled, no sound-alikes. 12-17 09:54:
        # "Oh, okay. I was thinking..." matched "okay, Iris" by sound and it answered a question nobody asked
        self.called_exact = safety.CalledCheck(names, fuzzy=False)
        self.bye, self.sleep = safety.bye_regex(names), safety.sleep_regex(names)
        if cfg.stats.tool:
            from .stats import stats_tool
            self.backend.extra_tools = [t for t in getattr(self.backend, "extra_tools", []) if t.name != "repeater_stats"]
            self.backend.extra_tools.append(stats_tool(self, cfg.stats.say_callsigns))
        self.feedback = None
        if cfg.feedback.enabled:
            from .feedback import FeedbackBox
            self.feedback = FeedbackBox(cfg.data("feedback.jsonl"), cfg.feedback.max_per_day,
                                        current=lambda: self._chirped.get("current"), log=self.log)
            self.backend.extra_tools = [t for t in getattr(self.backend, "extra_tools", []) if t.name != "note_feedback"]
            self.backend.extra_tools.append(self.feedback.tool())
        self.memory = None
        if cfg.memory.enabled:
            from .memory import Memory
            # whose notes: only the caller known in the conversation now (theirs, never anyone else's)
            self.memory = Memory(cfg.data("memory.json"),
                                 conv_call=lambda: self.conv.get("speaker") if self.conv.get("history") else None,
                                 log=self.log, llm=self._sketch_llm(cfg), names=cfg.memory.names)
            names = {t.name for t in self.memory.tools()}
            self.backend.extra_tools = [t for t in getattr(self.backend, "extra_tools", []) if t.name not in names]
            self.backend.extra_tools.extend(self.memory.tools())
        self.recap = None
        if cfg.recap.enabled:
            from .recap import Recap
            self.recap = Recap(cfg.data("recap.jsonl"), llm=self._text_llm(cfg, cfg.recap, "recap"),
                               keep_hours=cfg.recap.keep_hours, callers=cfg.recap.callers,
                               attribute=cfg.recap.attribute,
                               speaker=self.memory.speaker if self.memory is not None else None,
                               checkins=lambda since: [d["call"] for d in self.tracker.summary(since)["calls"]
                                                       if d.get("tx")] if self.tracker is not None else [],
                               log=self.log)
            self.backend.extra_tools = [t for t in getattr(self.backend, "extra_tools", []) if t.name != "net_recap"]
            self.backend.extra_tools.append(self.recap.tool())
        from .extras import Extras
        from .jammer import JamWatch
        self.extras = Extras(self)
        self.jam = JamWatch(cfg.data_dir, log=self.log)
        names = {t.name for t in self.extras.tools()}
        self.backend.extra_tools = [t for t in getattr(self.backend, "extra_tools", []) if t.name not in names]
        self.backend.extra_tools.extend(self.extras.tools())
        from . import plugins as plugin_mod
        self.plugins = plugin_mod.load(self, cfg.plugins, self.log)
        self.kraken = next((p.kraken for p in self.plugins if p.name == "kraken"), None)   # direction finding
        for pl in self.plugins:
            names = {t.name for t in pl.tools()}
            self.backend.extra_tools = [t for t in getattr(self.backend, "extra_tools", []) if t.name not in names]
            self.backend.extra_tools.extend(pl.tools())
        extra = "".join("\n" + pl.instructions().rstrip() for pl in self.plugins if pl.instructions().strip())
        self._base_for = lambda loc: prompt.base_instructions(
            cfg, cfg.assistant.web_search and self.backend.supports_web_search, stats_tool=cfg.stats.tool,
            location=loc) + extra
        self._base = self._base_for(cfg.station.location)
        lim, st = cfg.limits, cfg.station
        self.settings = {"enabled": True, "voice": self.backend.voice, "id_style": cfg.station.id_style,
                         "location": cfg.station.location,
                         "tx_gain": lim.tx_gain, "threshold": cfg.wake.threshold, "context_s": lim.context_s,
                         "follow_s": lim.follow_s, "rate_max": lim.rate_max, "max_reply_s": lim.max_reply_s,
                         "ack": cfg.ack.enabled, "ack_sound": cfg.ack.sound, "thinking": cfg.ack.thinking,
                         "announce": cfg.announce.enabled, "announce_every_min": cfg.announce.every_min,
                         "announce_quiet_min": cfg.announce.quiet_min, "announce_greeting": cfg.announce.greeting,
                         "announce_role": cfg.assistant.role, "announce_weather": cfg.announce.weather,
                         "announce_times": list(cfg.announce.times), "announce_text": cfg.announce.text,
                         "on_air_windows": [list(w) for w in cfg.on_air.windows], "on_air_days": list(cfg.on_air.days),
                         "station_call": st.callsign.upper(), "owner_call": (st.licensee or st.callsign).upper(),
                         "owner_name": st.operator_name, "xai_team_id": cfg.usage.xai_team_id,
                         "demo_capture": cfg.capture.demo, "wake_capture": cfg.capture.wake,
                         "auto_on_at": 0.0,
                         "chime_questions": cfg.chime.questions, "chime_corrections": cfg.chime.corrections,
                         "chime_mentions": cfg.chime.mentions, "chime_gap_min": cfg.chime.gap_min,
                         "clock": cfg.clock.enabled, "clock_style": cfg.clock.style,
                         "clock_windows": [list(w) for w in cfg.clock.windows],
                         "wx_alerts": False, "band_tool": False, "sat_tool": False, "sat_headsup": False,
                         "spots_tool": False, "net_helper": False, "briefing": False, "jam_watch": False,
                         "announce_updates": False, "holiday": False, "jam_warning": False,
                         "kraken": False, "kraken_stations": []}   # set by the overnight guard's tripwire: when it switches itself back on
        self._announce = {"last": time.time(), "played": None, "force": False}   # not right after a (re)start
        from .weather import SiteWeather, parse_coords
        xy = parse_coords(st.coords)
        if st.coords and not xy:
            self.log("station coords not understood (want \"latitude,longitude\"): no weather in introductions")
        self.site_weather = SiteWeather(xy, st.site, st.units, self.log) if xy else None
        self._wcap: dict[str, tuple] = {}   # transmissions waiting for their wake capture label
        self.answered: list[float] = []
        self._limit_said = 0.0
        self._call_asked = 0.0             # when it last asked for a callsign (overnight guard)
        self._call_again = 0.0             # when it last said a given callsign didn't check out
        self._chime = {"last": 0.0, "checked": 0.0}
        self._clock = {"hour": time.strftime("%Y%m%d%H"), "force": False, "busy": False}   # not right after a (re)start   # the last chime-in, the last check with the AI
        self._last_rx = 0.0                 # when the latest transmission started (a chime-in waits for silence)
        self._hits: list[float] = []        # filter hits inside the guard's windows (the tripwire)
        self._woke: set[str] = set()        # transmissions the wake model took (the rescue skips them)
        self._answering: set[str] = set()   # transmissions already being answered: at most once each
        self._answer_lock = threading.Lock()
        self._rescue_lock = threading.Lock()
        self._chirped: dict[str, str | None] = {"key": None, "current": None}
        self._hold = {"active": False, "end": 0.0}
        self.conv = {"until": 0.0, "history": [], "played": 0.0, "last": 0.0}   # played: when the last answer ends
        self._named: dict | None = None   # a bare "Hey Iris" (name, then unkey): its audio and until when it waits
        self.recs: list[dict] = []
        self._voice_cache: list[dict] | None = None
        self.hist_dir = cfg.data("history")
        from .usage import KeyStore, ProviderMeter
        self.keys = KeyStore(cfg.data(os.path.join("secrets", "provider-keys.json")))
        self.provider_meter = ProviderMeter(self.keys, lambda: self.settings.get("xai_team_id", ""),
                                            refresh_s=cfg.usage.refresh_min * 60, log=self.log)
        self.load_settings()
        self.load_activity()
        self.write_sounds()
        if transcriber is None and start_threads:
            transcriber = make_transcriber(cfg, self.backend)
        verifier = Verifier(cfg.data("callsigns-checked.json"), log=self.log) if cfg.tracker.verify else None
        self.verifier = verifier
        self.tracker = Tracker(transcriber, cfg.data("calls.jsonl"), self.log, on_text=self.on_transcript,
                               workers=cfg.tracker.workers, min_s=cfg.tracker.min_s,
                               verifier=verifier) if transcriber else None

    # ---------------------------------------------------------------- logging
    def log(self, *a) -> None:
        line = time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a)
        print(line, flush=True)
        path = self.cfg.data("irisrf.log")
        try:
            if os.path.exists(path) and os.path.getsize(path) > LOG_MAX_BYTES:
                os.replace(path, path + ".1")
            with open(path, "a") as f:
                f.write(line + "\n")
        except OSError:
            pass
        self.events.append(line[11:])
        del self.events[:-200]

    # ---------------------------------------------------------------- files the node plays
    def _play(self, name: str) -> str:
        return os.path.join(self.cfg.node.play_dir, name)

    def write_sounds(self) -> None:
        """The chirps and the silent clips, written into the play directory (made from formulas: sounds.py)."""
        for sid in sounds.ids():
            p = self._play(f"ack_{sid}.wav")
            if not self._usable(p):
                write_wav(p, sounds.make(sid))
        if not self._usable(self._play("hold.wav")):
            write_wav(self._play("hold.wav"), np.zeros(int(HOLD_S * RATE), np.int16))
        for i in range(sounds.THINKING_VARIANTS):
            p = self._play(f"thinking{i}.wav")
            if not self._usable(p):
                write_wav(p, sounds.thinking(i, HOLD_S))
        if not os.path.exists(self._play("silence.wav")):   # for rpt.conf idrecording when IDing by voice
            write_wav(self._play("silence.wav"), np.zeros(int(0.05 * RATE), np.int16))

    @staticmethod
    def _usable(path: str) -> bool:
        """A made-once clip that's really there: a power cut can leave it empty (12-14: "Checking on that" was 0
        bytes after one and failed every time)."""
        try:
            return os.path.getsize(path) > 44
        except OSError:
            return False

    def spoken_clip(self, name: str, text: str, loud: bool = False) -> str:
        """A fixed sentence in the current voice, made once and kept (e.g. "Checking on that.")."""
        tag = hashlib.sha1(f"{self.backend.name}|{self.backend.voice}|{text}".encode()).hexdigest()[:8]
        fn = f"{name}_{_slug(self.backend.voice)}_{tag}.wav"
        path = self._play(fn)
        if not self._usable(path):
            x = self.backend.speak(text)
            write_wav(path + ".tmp", louder(x, float(self.settings["tx_gain"])) if loud else x)
            with open(path + ".tmp", "rb") as f:
                os.fsync(f.fileno())                 # on the card before it's used: power cuts happen
            os.replace(path + ".tmp", path)
        return fn

    def id_file(self) -> str:
        """The station ID clip played after every answer: Morse (made here) or the callsign in the current voice
        ("stroke" for a /suffix). Made once per callsign and kept."""
        st, call = self.cfg.station, str(self.settings["station_call"])
        if self.settings["id_style"] == "cw":
            fn = f"id_cw_{_slug(call)}_{int(st.cw_wpm)}_{int(st.cw_tone_hz)}.wav"
            if not self._usable(self._play(fn)):
                write_wav(self._play(fn), morse(call, st.cw_wpm, st.cw_tone_hz))
            return fn
        custom = st.id_text if st.id_text and call == st.callsign.upper() else ""   # id_text is for the config's callsign
        return self.spoken_clip("id", custom or spell_out(call))

    # ---------------------------------------------------------------- the node: queue clips, keep it keyed
    def _queue(self, name: str, secs: float) -> None:
        """Queue a clip on the node and keep track of when the queue will run dry."""
        base = os.path.join(self.cfg.node_play_dir, name[:-4] if name.endswith(".wav") else name)
        self.ami.localplay(self.cfg.node.number, base)
        self._hold["end"] = max(time.time(), self._hold["end"]) + self.cfg.node.telemwait_s + secs

    def _keeper(self) -> None:
        """While the answer is being made, keep one silent clip queued so the node never unkeys between the chirp
        and the answer (each queued clip starts telemwait after the one before)."""
        t0, n = time.time(), 0
        while self._hold["active"] and time.time() - t0 < self.cfg.limits.hold_max_s:
            if self._hold["end"] - time.time() < 0.6:
                try:
                    # "computing" bleeps (rotating variants) so people hear it's working on it, or silence
                    clip = f"thinking{n % sounds.THINKING_VARIANTS}" if self.settings.get("thinking") else "hold"
                    n += 1
                    self._queue(clip, HOLD_S)
                except Exception as e:
                    self.log("hold failed:", repr(e)[:100])
                    break
            time.sleep(0.1)
        self._hold["active"] = False

    def start_hold(self) -> None:
        if not self._hold["active"]:
            self._hold["active"] = True
            threading.Thread(target=self._keeper, daemon=True).start()

    def stop_hold(self) -> None:
        self._hold["active"] = False

    def chirp(self, key: str | None = None) -> None:
        """The acknowledgement: the question was heard, the answer is coming. Once per transmission, and only after
        the backend confirmed the name (nothing is transmitted before that)."""
        if not self.settings["ack"]:
            return
        key = key if key is not None else self._chirped["current"]
        if key is not None and self._chirped["key"] == key:
            return
        self._chirped["key"] = key
        try:
            name = f"ack_{self.settings['ack_sound']}.wav"
            x, _ = read_wav(self._play(name))
            self._queue(name, len(x) / RATE)
            self.start_hold()
        except Exception as e:
            self.log("couldn't chirp:", repr(e)[:120])

    def say_checking(self) -> None:
        try:
            f = self.spoken_clip("filler", "Checking on that.", loud=True)
            x, _ = read_wav(self._play(f))
            self._queue(f, len(x) / RATE)
            self.log('slow answer: said "Checking on that"')
        except Exception as e:
            self.log("couldn't say checking:", repr(e)[:120])

    def say_sorry(self) -> None:
        try:
            f = self.spoken_clip("sorry", "Sorry, I couldn't get an answer for that one. Please try asking again.",
                                 loud=True)
            x, _ = read_wav(self._play(f))
            self._queue(f, len(x) / RATE)
            self.log('no answer in time: said "Sorry"')
        except Exception as e:
            self.log("couldn't say sorry:", repr(e)[:120])

    def transmit(self, answer: np.ndarray) -> float:
        """The answer, a short pause, the station ID; louder; played. Returns its length in seconds."""
        idx, _ = read_wav(self._play(self.id_file()))
        out = louder(np.concatenate([answer, np.zeros(int(0.3 * RATE), np.int16), idx]),
                     float(self.settings["tx_gain"]))
        write_wav(self._play("reply.wav"), out)
        self.stop_hold()
        self._queue("reply", len(out) / RATE)
        return len(out) / RATE

    # ---------------------------------------------------------------- one transmission
    def off_switch(self) -> bool:
        """The OFF file in the data directory (see README): wins over the web page's switch."""
        return os.path.exists(self.cfg.data("OFF"))

    def off(self) -> bool:
        st = self.settings
        if not st["enabled"] and st.get("auto_on_at") and time.time() >= st["auto_on_at"]:
            st.update(enabled=True, auto_on_at=0.0)   # the tripwire's time is up
            self.save_settings()
            self.log("overnight guard: the tripwire's time is up: switched back on")
        return self.off_switch() or not st["enabled"]

    # ---------------------------------------------------------------- the overnight guard
    def guarded(self, now: float | None = None) -> float | None:
        """Inside one of the guard's windows: when it ends; else None."""
        g = self.cfg.guard
        return window_end(g.windows, g.days, time.time() if now is None else now) if g.windows else None

    def _filter_hit(self, rec: dict) -> None:
        """A filter hit (profanity, repeat-after-me...). Inside the guard's windows, enough of them close together
        switch it off until the window ends (the web page's switch turns it back on sooner)."""
        g, now = self.cfg.guard, time.time()
        end = self.guarded(now)
        if not g.trip_hits or end is None:
            return
        self._hits = [h for h in self._hits if now - h < g.trip_min * 60] + [now]
        if len(self._hits) < g.trip_hits:
            return
        self._hits = []
        self.settings.update(enabled=False, auto_on_at=round(end))
        self.save_settings()
        rec["tripped"] = True
        self.log(f"TRIPWIRE: {g.trip_hits} filter hits in {g.trip_min:.0f} min: switched off until "
                 f"{time.strftime('%a %H:%M', time.localtime(end))} (or until switched back on from the web page)")

    def _guard_pending(self) -> bool:
        return bool(self.cfg.guard.callsign and self.guarded() is not None and not self.conv.get("call"))

    def recent_licensed(self) -> set[str]:
        """Licensed calls heard on this node lately (cache only)."""
        tr = getattr(self, "tracker", None)
        return tr.licensed() if tr is not None and self.verifier is not None else set()

    def _misheard(self, calls: list[str]) -> tuple[str, str, str] | None:
        """(heard, licensed call, why) when an unlicensed call was most likely a mishearing: one character off a
        licensed call heard here lately, else exactly one licensed sound-alike ("KP1EZW" -> "KB1EZW", 12-18)."""
        recent = self.recent_licensed()
        for c in calls:
            near = sorted(x for x in recent if _one_off(c, x))
            if len(near) == 1:
                return c, near[0], "heard here lately"
        if self.verifier is None:
            return None
        from concurrent.futures import ThreadPoolExecutor
        for c in calls:
            alts = sound_alikes(c)[:24]
            with ThreadPoolExecutor(8) as ex:
                ok = [a for a, v in zip(alts, ex.map(self.verifier.check, alts), strict=True) if v]
            if len(ok) == 1:
                return c, ok[0], "sounds alike"
        return None

    def _licensed(self, heard: str, follow: bool, rec: dict) -> bool:
        """Inside the guard's windows (callsign on): the question must carry a licensed callsign; a follow-up in a
        conversation opened with one counts. A call that doesn't check out is taken as a licensed one it was most likely
        misheard from (see _misheard). Otherwise it asks for one (at most every 10 minutes), or, when they gave one
        that didn't check out, asks them to say it again (at most every 2 minutes), and doesn't answer."""
        g, conv = self.cfg.guard, self.conv
        if not g.callsign or self.guarded() is None:
            return True
        if follow and conv.get("call"):
            return True
        conv["call"] = None
        calls = list(dict.fromkeys(c for c, _ in find_calls(heard)[0]))
        unchecked = None
        for c in calls:
            ok = self.verifier.check(c) if self.verifier is not None else True
            if ok:
                conv["call"] = rec["call"] = c
                return True
            if ok is None:
                unchecked = c
        if unchecked:   # the license data couldn't be reached: don't hold it against them
            conv["call"] = rec["call"] = unchecked
            self.log(f"overnight guard: couldn't check {unchecked} (license data unreachable): answered")
            return True
        fixed = self._misheard(calls)
        if fixed:
            conv["call"] = rec["call"] = fixed[1]
            self.log(f"overnight guard: heard {fixed[0]}, taken as {fixed[1]} ({fixed[2]}): answered")
            return True
        rec["result"] = "no callsign"
        self.log(f"overnight guard: no licensed callsign in the question ({', '.join(calls) or 'none heard'}): "
                 "not answered")
        now = time.time()
        if calls and now - self._call_again > 120:   # they gave one: say it didn't check out, don't go silent
            self._call_again = self._call_asked = now
            try:
                f = self.spoken_clip("callsign_again", "I couldn't confirm that callsign. Please say it again, "
                                     "slowly, with your question.")
                y, _ = read_wav(self._play(f))
                self.transmit(y)
                self.log("asked for the callsign again")
            except Exception as e:
                self.log("couldn't ask for the callsign again:", repr(e)[:100])
        elif not calls and now - self._call_asked > 600:
            self._call_asked = now
            try:
                f = self.spoken_clip("callsign", "Overnight I answer licensed stations only. Please key up again "
                                     "with your callsign and your question.")
                y, _ = read_wav(self._play(f))
                self.transmit(y)
                self.log("asked for a callsign")
            except Exception as e:
                self.log("couldn't ask for a callsign:", repr(e)[:100])
        return False

    def handle(self, paths: list[str], key: str) -> None:
        """One received transmission. Its record (no words kept unless the assistant was asked) goes to the activity
        file for the web page's charts."""
        rec = {"id": key, "t": archive.key_time(key), "result": "no wake word", "asked": False, "transmitted": False}
        try:
            rec["t_wait"] = round(time.time() - max(os.path.getmtime(p) for p in paths), 2)
        except OSError:
            pass
        t0 = time.time()
        try:
            self._handle(paths, key, rec)
        finally:
            rec["t_total"] = round(rec.get("t_wait", 0) + time.time() - t0, 2)
            if rec["result"] != "old":
                self.record(rec)

    def _handle(self, paths: list[str], key: str, rec: dict) -> None:
        parts = []
        for p in paths:
            try:
                parts.append(read_wav(p))
            except Exception:
                pass
        if not parts:
            return
        sr = parts[0][1]
        x = np.concatenate([a for a, r in parts if r == sr])
        dur = len(x) / sr
        rec.update(secs_rx=round(dur, 1), pieces=len(paths))
        if len(paths) > 1:
            self.log(f"{len(paths)} receptions joined into one transmission ({dur:.1f}s)")
        if is_cw_id(x, sr):
            # the repeater's Morse ID: no person, nothing to answer or transcribe, and it doesn't end a quiet spell
            rec.update(result="repeater ID", machine=True)
            self.log(f"repeater ID (Morse, {dur:.1f}s): ignored")
            return
        if self.settings.get("jam_watch"):
            try:
                self.jam.note_tx(archive.tx_events(self.cfg.node.archive_dir, key))
                j = self.jam.check(key, archive.key_time(key), x, sr, paths, df=self.kraken.take if self.kraken else None)
                if j is not None:
                    rec["jam"] = j["kind"]
                    self.extras.jam_detected()
            except Exception as ex:
                self.log("jammer watch failed:", repr(ex)[:120])
        tw = time.time()
        t, score = self.wake.find(x, sr) if self.wake is not None else (None, 0.0)
        if t is None and self.stream is not None and dur > 2 * self.wake.window_s:
            t2, s2 = self.stream.result(key, dur)        # the middle, scanned while it was being received
            score = max(score, s2)
            if t2 is not None and t2 <= dur:
                t = t2
                self.log(f"wake word in the middle of a long transmission (score {s2:.2f}) at {t:.1f}s of {dur:.1f}s")
        rec.update(wake_score=round(float(score), 3), wake=t is not None, t_wake=round(time.time() - tw, 2))
        if self.settings.get("wake_capture") and (t is not None or score >= self.cfg.capture.wake_near):
            self._wcap[key] = (x, sr, t, float(score))   # labelled and saved by record() once the outcome is known
            while len(self._wcap) > 50:
                self._wcap.pop(next(iter(self._wcap)))
        started = archive.key_time(key)
        self._last_rx = max(self._last_rx, started)
        if started + dur < time.time() - self.cfg.limits.old_s:
            rec["result"] = "old"
            self.log("old recording (from before a restart): skipped")
            return
        if t is not None:
            self._woke.add(key)
        # every transmission goes to the background transcript (callsigns + rescue), only AFTER _woke is updated so
        # the rescue skips what the wake model already took; paused while off or outside the on-air hours (no speech-to-text use)
        if self.tracker is not None and not self.off() and self.on_air():
            self.tracker.add(key, started, round(dur, 1), wav_bytes(x, sr))
        conv, now = self.conv, time.time()
        # in conversation mode everything after the answer is a follow-up, even when the wake model fires on her name
        # ("thanks, Iris", "goodbye, Iris"): otherwise it would need the whole wake phrase and be thrown out
        # judged by when it STARTED: a long reply begun inside the window ends after it (12-14 20:31: 28.7 s,
        # started 4 s after the answer, finished 5 s after the window closed, and was taken for ordinary talk)
        in_conv = started < conv["until"] and started >= conv["played"] - 1
        if in_conv and t is not None:
            self.log(f"wake word (score {score:.2f}) during the conversation: taken as a follow-up")
            t = None
        follow = t is None and in_conv
        if t is None and started < conv["until"] and started < conv["played"] - 1:
            self.log("transmission from before the answer finished: not a follow-up")
        if t is None and (score >= 0.2 or dur >= 2.0):
            self.log(f"no wake word: best score {score:.2f} ({dur:.1f}s, {key})")
        named = self._named
        if t is None and not follow and named and named["key"] != key and named["end"] <= started <= named["until"]:
            # "Hey Iris" <unkey, courtesy tone> "what time is it?": the question goes with the name before it
            self._named = None
            gap = np.zeros(int(0.3 * sr), dtype=x.dtype)
            x = np.concatenate([resample(named["x"], named["sr"], sr).astype(x.dtype), gap, x])
            self.log(f"the question after a bare wake word ({started - named['end']:.1f}s later): answering both together")
            rec["after_name"] = named["key"]
            self._chirped["current"] = key
            if now >= conv["until"] and now - conv["last"] > self.settings["context_s"]:
                conv["history"] = []
            self.answer(x, sr, key, rec, False, 0.0)
            return
        if t is not None and not follow and len(x) - int(t * sr) < 0.5 * sr and not self.off() and self.on_air():
            # only the name: they'll likely key up again with the question
            self._named = {"key": key, "x": x, "sr": sr, "end": started + dur,
                           "until": started + dur + float(self.cfg.limits.name_wait_s)}
            rec["result"] = "name only"
            self.log(f"wake word (score {score:.2f}) and nothing after it: waiting {self.cfg.limits.name_wait_s:.0f}s for the question")
            return
        if t is None and not follow:
            if conv["history"] and now >= conv["until"] and now - conv["last"] > self.settings["context_s"]:
                conv["history"] = []      # the conversation is over: forget it
            return
        self._chirped["current"] = key
        if t is not None:
            self.log(f"wake word (score {score:.2f}) at {t:.1f}s of {dur:.1f}s")
            if now >= conv["until"] and now - conv["last"] > self.settings["context_s"]:
                conv["history"] = []      # a new conversation: nothing asked recently
        else:
            self.log(f"follow-up in the conversation ({dur:.1f}s)")
            t = 0.0
        self.answer(x, sr, key, rec, follow, t)

    def on_transcript(self, key: str, text: str, wav: bytes) -> None:
        """The background transcript of one transmission: the rescue first, then (if switched on) a chime-in."""
        self.rescue(key, text, wav)
        if self.memory is not None:
            self.memory.hear(text)
        if self.recap is not None and key not in self._woke:   # questions to her aren't the net's talk
            self.recap.hear(text)
        if key not in self._woke:
            self.maybe_chime(key, text, wav)

    # ---------------------------------------------------------------- chiming in (not called)
    def chime_kind(self, text: str) -> str | None:
        """Which switched-on kind of chime-in this transcript could be, or None. Only a candidate: the AI decides."""
        st, t = self.settings, text or ""
        if st.get("chime_mentions") and (self.called_exact.exact.search(t) is None) and (
                safety.AI_TALK.search(t) or re.search(rf"\b(?:{safety._names(self.cfg.assistant.all_aliases())})\b", t, re.I)):
            return "mentions"
        if st.get("chime_questions") and safety.QUESTION.search(t):
            return "questions"
        if st.get("chime_corrections") and safety.FACTY.search(t) and len(t.split()) >= 6:
            return "corrections"
        return None

    def chime_allowed(self, now: float) -> bool:
        st = self.settings
        return (not self.off() and self.on_air(now) and self.guarded(now) is None
                and now - self._chime["last"] >= float(st["chime_gap_min"]) * 60
                and now >= self.conv["until"] and now >= self.conv["played"] + 2)

    def maybe_chime(self, key: str, text: str, wav: bytes, wait: bool = True) -> None:
        now = time.time()
        kind = self.chime_kind(text)
        if kind is None or key in self._answering or not self.chime_allowed(now):
            return
        if now - self._chime["checked"] < self.cfg.chime.check_gap_s:
            return
        self._chime["checked"] = now
        if wait:
            threading.Thread(target=self._chime_in, args=(key, kind, wav), daemon=True).start()
        else:
            self._chime_in(key, kind, wav, wait=False)

    def _chime_in(self, key: str, kind: str, wav: bytes, wait: bool = True) -> None:
        x, sr = read_wav(wav)
        started = archive.key_time(key)
        if wait:
            delay = started + len(x) / sr + self.cfg.chime.wait_s - time.time()
            if delay > 0:
                time.sleep(delay)

        def someone_spoke() -> bool:
            return self._last_rx > started + 0.5 or self._rx_busy()
        if someone_spoke() or not self.chime_allowed(time.time()):
            self.log(f"chime-in ({kind}): someone else spoke first, or not now: stays quiet")
            return
        kinds = [k for k in CHIME_KINDS if self.settings.get("chime_" + k)]
        ctx = AskContext(instructions=prompt.chime(self.instructions(), kinds), followup=True,
                         called=lambda s: True, slow_s=self.cfg.limits.slow_s,
                         accept_text=lambda s: not (safety.SKIP.fullmatch(s) or safety.answer_refused(s)), log=self.log)
        t0 = time.time()
        try:
            ans = self.backend.ask(resample(x, sr, RATE), ctx)
        except Exception as e:
            self.log(f"chime-in ({kind}): backend error:", repr(e)[:200])
            return
        heard, text, audio = ans.heard.strip(), ans.text.strip(), ans.audio
        if (not text or safety.SKIP.fullmatch(text) or not len(audio) or safety.answer_refused(text)
                or safety.question_refused(heard)):
            self.log(f"chime-in ({kind}): nothing to add ({time.time() - t0:.1f}s)")
            return
        if someone_spoke() or self.off():
            self.log(f"chime-in ({kind}): someone keyed up meanwhile: dropped")
            return
        max_s = min(float(self.settings["max_reply_s"]), 20.0)
        if len(audio) > max_s * RATE:
            audio = cut_at_pause(audio, max_s)
        rec = {"id": key + "c", "t": time.time(), "result": "chimed in", "chime": kind, "asked": True,
               "transmitted": True, "heard": heard, "answer": text, "t_ai": round(time.time() - t0, 2),
               "secs_a": round(len(audio) / RATE, 1), "tools": list(ans.tools)}
        if ans.usage:
            rec["tokens"] = dict(ans.usage)
        try:
            secs = 0.0
            if self.settings.get("ack"):
                snd = f"ack_{self.settings['ack_sound']}.wav"
                c, _ = read_wav(self._play(snd))
                self._queue(snd, len(c) / RATE)
                secs = len(c) / RATE
            secs += self.transmit(audio)
        except Exception as e:
            self.log(f"chime-in ({kind}): couldn't transmit:", repr(e)[:120])
            return
        now = time.time()
        self._chime["last"] = now
        self.answered.append(now)
        self.conv["played"] = now + secs + 1.0     # no conversation mode: they call it if they want more
        rec.update(secs_tx=round(secs, 1), audio=self.save_history(rec["id"]))
        self.log(f"CHIME-IN ({kind}): heard {heard!r}  said {text!r}  ({secs:.1f}s)")
        self.record(rec)

    # ---------------------------------------------------------------- the talking clock
    def clock_text(self, now: float | None = None) -> str:
        """ "Good morning! It's ten o'clock. On Blackstrap Hill it's 28 degrees and clear, with a west wind at 8 miles
        per hour." (friendly) or "The time is 10 AM. Blackstrap Hill: 28 degrees, clear, west wind 8 miles per hour."
        (terse). The weather part is left out when it can't be had."""
        lt = time.localtime(time.time() if now is None else now)
        h, m = lt.tm_hour, lt.tm_min
        terse = self.settings.get("clock_style") == "terse"
        sw = getattr(self, "site_weather", None)
        w = sw.current() if sw is not None else None
        alerts = sw.alerts() if sw is not None else []
        place = (sw.place if sw is not None else "") or "the repeater site"
        if terse:
            text = f"The time is {h % 12 or 12}{'' if m == 0 else f':{m:02d}'} {'AM' if h < 12 else 'PM'}."
            if w:
                parts = [f"{w['temp']} degrees" if "temp" in w else "", w.get("sky", ""),
                         w.get("wind", "")]
                parts = [p for p in parts if p]
                if parts:
                    text += f" {place[0].upper() + place[1:]}: " + ", ".join(parts) + "."
        else:
            greet = "Good morning" if 4 <= h < 12 else "Good afternoon" if 12 <= h < 17 else "Good evening"
            if (h, m) in ((0, 0), (12, 0)):
                said = "midnight" if h == 0 else "noon"
            else:
                said = spoken_time(f"{h:02d}:{m:02d}")
                if m == 0:
                    said = said.replace(" in the", " o'clock in the").replace(" at night", " o'clock at night")
            text = f"{greet}! It's {said}."
            if w and ("temp" in w or "sky" in w):
                bits = []
                if "temp" in w:
                    bits.append(f"{w['temp']} degrees")
                if w.get("sky"):
                    bits.append(w["sky"])
                text += f" On {place} it's " + " and ".join(bits)
                if w.get("wind") == "calm":
                    text += ", and the wind is calm."
                elif w.get("wind"):
                    text += ", with a " + w["wind"].replace("wind ", "wind at ") + "."
                else:
                    text += "."
        for a in alerts:
            text += f" A {a} is in effect."
        return text

    def jam_mark(self, who: str = "") -> dict:
        return self.jam.mark(self.cfg.node.archive_dir, who)

    def clock_now(self) -> dict:
        self._clock["force"] = True
        self.log("talking clock requested from the web page: plays at the next quiet moment")
        return {"ok": True}

    def maybe_clock(self, now: float | None = None, wait: bool = True) -> bool:
        """Near the top of the hour, inside the clock's hours, when the frequency is quiet: the time and the weather.
        Returns True if it started."""
        now = time.time() if now is None else now
        st, c = self.settings, self._clock
        if c["busy"]:
            return False
        force = c["force"]
        hour = time.strftime("%Y%m%d%H", time.localtime(now))
        if not force:
            if (not st.get("clock") or self.off() or not self.on_air(now) or c["hour"] == hour
                    or window_end(st.get("clock_windows"), [0, 1, 2, 3, 4, 5, 6], now) is None):
                return False
            if time.localtime(now).tm_min >= self.cfg.clock.max_late_min:
                c["hour"] = hour
                self.log("talking clock: no quiet moment near the top of the hour: skipped")
                return False
        last_rx = max([r.get("t", 0) + r.get("secs_rx", 0) for r in self.recs[-20:] if not r.get("machine")] or [0])
        if (now - last_rx < self.cfg.clock.quiet_s or self._rx_busy() or now < self.conv["until"]
                or now < self.conv["played"] + 30):
            return False
        if not force:
            c["hour"] = hour
        c.update(force=False, busy=True)
        if wait:
            threading.Thread(target=self._clock_play, daemon=True).start()
        else:
            self._clock_play()
        return True

    def _clock_play(self) -> None:
        try:
            text = self.clock_text()
            x = self.backend.speak(text)
            write_wav(self._play("clock.wav"), x)
            if self._rx_busy():
                self.log("talking clock: someone keyed up: dropped")
                return
            secs = self.transmit(read_wav(self._play("clock.wav"))[0])
            self.conv["played"] = time.time() + secs + 1.0
            self.log(f"talking clock on the air ({secs:.1f}s): {text!r}")
        except Exception as e:
            self.log("talking clock failed:", repr(e)[:120])
        finally:
            self._clock["busy"] = False

    def rescue(self, key: str, text: str, wav: bytes) -> None:
        """The background transcript has the assistant's name but the wake model missed it: answer it now."""
        if key in self._woke or not self.called_exact.search(text or "") or self.off() or not self.on_air():
            return
        x, sr = read_wav(wav)
        if archive.key_time(key) + len(x) / sr < time.time() - 30:
            return   # ended more than 30 s ago: too late to be useful
        self._woke.add(key)
        if self.settings.get("wake_capture"):
            self._wcap[key] = (x, sr, None, 0.0)
        self.log(f"wake word missed by the model but the transcript has it ({key}): answering")
        with self._rescue_lock:
            rec = {"id": key, "t": archive.key_time(key), "result": "no wake word", "asked": False,
                   "transmitted": False, "rescued": True}
            try:
                self._chirped["current"] = key
                self.answer(x, sr, key, rec, follow=False)
            finally:
                self.record(rec)

    def answer(self, x: np.ndarray, sr: int, key: str, rec: dict, follow: bool, t: float = 0.0) -> None:
        try:
            self._answer(x, sr, key, rec, follow, t)
        finally:
            self.stop_hold()

    def _their_notes(self, follow: bool) -> str:
        """In a conversation, what it knows about the caller (memory.py): their name, notes and sketch, theirs only."""
        if self.memory is None or not follow or not self.conv.get("history"):
            return ""
        from .memory import prompt_lines
        call = self.conv.get("speaker")
        m = self.memory
        return prompt_lines(call, m.notes(call), m.profile(call), m.name(call)) if call else ""

    def _sketch_llm(self, cfg):
        """The text model for personality sketches ([memory] learn), or None."""
        return self._text_llm(cfg, cfg.memory, "memory: sketches") if cfg.memory.learn else None

    def _text_llm(self, cfg, m, what: str):
        """A text model from a section with model / api_base / key_env / key_file, or None (no key)."""
        from .backends.llm import OpenAICompatLLM
        from .config import secret
        s = {"key_env": m.key_env, "key_file": m.key_file or cfg.backend.get("xai", {}).get("key_file", "")}
        key = secret(s, "key", required=False)
        if not key:
            self.log(f"{what}: no key for the text model: off")
            return None
        return OpenAICompatLLM(m.api_base, m.model, key, tools=False, log=self.log)

    def _for_it(self, heard: str, secs: float) -> bool:
        """A follow-up (no wake word) is for her unless it talks ABOUT her without speaking to her ("what did I call
        her? I thought I said Iris"), or runs long without her name spoken to her (people talking on the frequency).
        12-18 07:51 and 07:55: she answered two hams discussing her, one about whether an AI belongs on the repeater."""
        to_her, about = safety.talks_about(heard, self.names)
        long = secs > self.cfg.limits.follow_long_s
        self._for_it_why = "talk about it, not to it" if about else f"{secs:.0f}s of talk, not to it" if long else None
        return to_her or not (about or long)

    def _rate_limited(self, rec: dict, follow: bool = False) -> bool:
        lim, now = self.cfg.limits, time.time()
        recent = [a for a in self.answered if now - a < lim.rate_window_s]
        rate_max = int(self.settings["rate_max"])
        if self.cfg.guard.rate_max > 0 and self.guarded(now) is not None:   # overnight: the guard's (lower) limit
            rate_max = min(rate_max, int(self.cfg.guard.rate_max))
        too_many = len(recent) >= rate_max
        too_soon = not follow and bool(recent) and now - recent[-1] < lim.rate_gap_s   # conversation replies may be quick
        if not too_many and not too_soon:
            return False
        rec["result"] = "rate limit"
        if not too_many:   # just too soon after the last answer: skip it quietly, nothing said on the air
            self.log(f"less than {lim.rate_gap_s:.0f} s since the last answer: not answered")
            return True
        self.log(f"rate limit ({len(recent)} answers in {lim.rate_window_s / 60:.0f} min): not answered")
        if now - self._limit_said > lim.rate_window_s / 2:   # say it once, not on every try
            self._limit_said = now
            try:
                f = self.spoken_clip("limit", "I've answered a lot of questions. Give me a minute and try again.")
                y, _ = read_wav(self._play(f))
                self.transmit(y)
                self.log("told them about the rate limit")
            except Exception as e:
                self.log("couldn't say the rate limit:", repr(e)[:100])
        return True

    def _answer(self, x: np.ndarray, sr: int, key: str, rec: dict, follow: bool, t: float) -> None:
        with self._answer_lock:
            if key in self._answering:
                rec["result"] = "duplicate"
                return
            self._answering.add(key)
        if self.off():
            rec["result"] = "off"
            self.log("switched off: not answering")
            return
        if not self.on_air():
            rec["result"] = "outside hours"
            self.log("outside the on-air hours: not answering")
            return
        if (len(x) - int(t * sr) < (0.5 if not follow else self.cfg.limits.follow_min_s) * sr
                or (follow and is_beep(x, sr))):   # 12-14 21:04: a 1.98 s reply was dropped by a 2 s length rule
            rec["result"] = "too short"
            self.log("too short")
            return
        if self._rate_limited(rec, follow):
            return
        q = resample(x, sr, RATE)   # the whole transmission, wake phrase included: the name check needs it
        conv = self.conv
        said = []
        q_secs = len(x) / sr

        def checking() -> None:
            said.append(1)
            self.say_checking()
        ctx = AskContext(
            instructions=prompt.with_context(self.instructions(), conv["history"], follow) + self._their_notes(follow),
            # inside the overnight guard the question may yet be turned away: no "Checking on that" before it
            followup=follow, on_slow=None if follow or self._guard_pending() else checking,
            for_it=(lambda s: self._for_it(s, q_secs)) if follow else None,
            on_heard=None if follow else (lambda: self.chirp(key)),
            # a follow-up gets the chirp and the bleeps once the reply is known to be for it (not SKIP)
            on_answering=(lambda: self.chirp(key)) if follow else None,
            called=lambda s: bool(self.called.search(s or "")), slow_s=self.cfg.limits.slow_s,
            accept_text=lambda s: not (safety.SKIP.fullmatch(s) or safety.answer_refused(s)), log=self.log)
        t0 = time.time()
        try:
            ans = self.backend.ask(q, ctx)
        except Exception as e:
            rec["result"] = "backend error"
            self.log("backend error:", repr(e)[:300])
            if said:   # it told them it was checking: don't leave them hanging
                self.say_sorry()
            return
        heard, text, audio = ans.heard.strip(), ans.text.strip(), ans.audio
        rec.update(asked=True, heard=heard, answer=text, t_ai=round(time.time() - t0, 2),
                   secs_q=round(len(q) / RATE, 1), secs_a=round(len(audio) / RATE, 1), tools=list(ans.tools))
        if ans.usage:
            rec["tokens"] = dict(ans.usage)
        if self.backend.name == "pipeline":
            rec["stt_s"] = rec["secs_q"]   # the pipeline transcribes the question itself
        self.log(f"heard: {heard!r}  answer ({time.time() - t0:.1f}s): {text!r}")
        if not heard:
            rec["result"] = "no words"
            self.log("nothing understood: not answered")
            return
        called = self.called_exact if rec.get("rescued") else self.called
        if not follow and not called.search(heard):
            rec["result"] = "false trigger"
            self.log("false wake: its name isn't in the transcript: not answered")
            return
        if self.sleep.search(heard) and len(heard.split()) <= 6:
            conv["until"] = conv["last"] = 0.0
            conv["history"] = []
            rec["result"] = "sleep word"
            self.log("sleep word: conversation ended, nothing transmitted")
            return
        why = None if not follow or self._for_it(heard, q_secs) else self._for_it_why
        if why or safety.SKIP.fullmatch(text):
            rec["result"] = "not for it"
            self.log(f"not meant for it ({why}): stays quiet" if why else "not meant for it: stays quiet")
            conv["until"] = time.time() + float(self.settings["follow_s"])
            return
        if safety.question_refused(heard):
            rec["result"] = "refused (question)"
            self.log("question refused by the filter (profanity, repeat-after-me or rule-breaking request)")
            self._filter_hit(rec)
            return
        if safety.answer_refused(text) or not len(audio):
            rec["result"] = "refused (answer)"
            self.log("answer refused by the filter (profanity, a web address or phone number) or empty")
            if safety.BAD.search(text):
                self._filter_hit(rec)
            return
        if not self._licensed(heard, follow, rec):
            return
        max_s = float(self.settings["max_reply_s"])
        if len(audio) > max_s * RATE:
            audio = cut_at_pause(audio, max_s)
            self.log(f"answer cut at {len(audio) / RATE:.1f}s")
        secs = self.transmit(audio)
        rec.update(result="answered", transmitted=True, secs_tx=round(secs, 1), audio=self.save_history(rec["id"]))
        if self.settings.get("demo_capture"):
            try:
                self.save_demo(rec["id"], q, heard, text)
            except Exception as e:
                self.log("demo capture failed:", repr(e)[:100])
        self.answered.append(time.time())
        del self.answered[:-100]
        conv["played"] = time.time() + secs + 1.0
        self.log(f"transmitting {secs:.1f}s")
        if self.memory is not None:   # who is talking with it, for their notes on the next follow-up
            conv["speaker"] = self.memory.speaker(heard)   # falls back to the one already known in the conversation
        conv["history"] = (conv["history"] + [f"Radio user: {heard}", f"You: {text}"])[-12:]
        conv["last"] = time.time()
        if self.bye.search(heard):
            conv["until"] = conv["last"] = 0.0
            conv["history"] = []
            self.log("conversation ended")
        else:
            conv["until"] = time.time() + secs + float(self.settings["follow_s"])   # opens when the answer is played

    # ---------------------------------------------------------------- settings (changed from the web page)
    def instructions(self) -> str:
        """The base instructions plus whose station this is (from the settings: the web page can change it)."""
        st = self.settings
        return self._base + prompt.station_line(st.get("station_call", ""), st.get("owner_call", ""),
                                                 st.get("owner_name", ""))

    def apply_settings(self) -> None:
        self.backend.voice = str(self.settings["voice"])
        self._base = self._base_for(str(self.settings.get("location", "")))
        if self.wake is not None:
            self.wake.threshold = float(self.settings["threshold"])
        if hasattr(self.backend, "base_instructions"):
            self.backend.base_instructions = self.instructions()   # a warm connection is set up with these

    def update_settings(self, d: dict) -> dict:
        d = dict(d)
        keys = {KEY_SETTINGS[k]: str(d.pop(k) or "").strip() for k in list(d) if k in KEY_SETTINGS}
        for prov, key in keys.items():   # secrets: into the 0600 key file, never into settings.json or the page
            self.keys.set(prov, key)
            self.log(f"{prov} usage key {'saved' if key else 'removed'} from the web page")
        if keys:
            self.provider_meter.refresh_soon()
        d.pop("auto_on_at", None)   # only the tripwire sets it
        new = dict(self.settings)
        if "enabled" in d:
            new["auto_on_at"] = 0.0   # switched on or off by hand: the tripwire's timer no longer applies
        for k, v in d.items():
            if k not in new:
                continue
            if k in BOOL_SETTINGS:
                new[k] = bool(v)
            elif k in ("station_call", "owner_call"):
                c = re.sub(r"\s", "", str(v)).upper()
                if not CALLSIGN.fullmatch(c):
                    raise ValueError(f"{c or 'that'} doesn't look like a callsign")
                new[k] = c
            elif k == "owner_name":
                new[k] = re.sub(r"[\x00-\x1f]", " ", str(v)).strip()[:40]
            elif k == "location":
                txt = " ".join(re.sub(r"[\x00-\x1f{}]", " ", str(v)).split())
                if len(txt) > 80:
                    raise ValueError("location too long (80 characters at most)")
                new[k] = txt
            elif k == "xai_team_id":
                t = str(v).strip()
                if t and not re.fullmatch(r"[A-Za-z0-9-]{8,64}", t):
                    raise ValueError("bad team ID")
                new[k] = t
            elif k == "clock_style":
                new[k] = "terse" if v == "terse" else "friendly"
            elif k in ("on_air_windows", "clock_windows"):
                ws = []
                for w in list(v)[:6]:
                    a, b = str(w[0]), str(w[1])
                    if not (HHMM.fullmatch(a) and (HHMM.fullmatch(b) or b == "24:00")) or a == b:
                        raise ValueError("times must be HH:MM and a window can't start and end at the same time")
                    ws.append([a, b])
                new[k] = ws
            elif k == "on_air_days":
                new[k] = sorted({int(d) for d in v if 0 <= int(d) <= 6})
            elif k == "announce_times":
                ts = sorted({str(x) for x in list(v)[:6]})
                if not all(HHMM.fullmatch(x) for x in ts):
                    raise ValueError("times must be HH:MM")
                new[k] = ts
            elif k in ("announce_greeting", "announce_role", "announce_text"):
                txt = re.sub(r"[\x00-\x1f]", " ", str(v)).strip()
                if len(txt) > (60 if k == "announce_role" else 300):
                    raise ValueError("too long")
                new[k] = txt
            elif k == "voice":
                if not re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", str(v)):
                    raise ValueError("bad voice")
                new[k] = str(v)
            elif k == "ack_sound":
                if v not in sounds.ids():
                    raise ValueError("unknown sound")
                new[k] = v
            elif k == "kraken_stations":
                from .plugins.kraken import check_stations
                new[k] = check_stations(v)
            elif k == "id_style":
                new[k] = "cw" if v == "cw" else "voice"
            else:
                lo, hi = SETTING_LIMITS[k]
                new[k] = min(hi, max(lo, float(v)))
        old = dict(self.settings)
        self.settings.update(new)
        self.apply_settings()
        if any(new[k] != old[k] for k in ("id_style", "voice", "station_call")):
            try:
                self.id_file()   # make the new ID clip now, so a failure shows here and not on the air
            except Exception:
                self.settings.clear()
                self.settings.update(old)
                self.apply_settings()
                raise
        self.save_settings()
        changed = {k: v for k, v in self.settings.items() if old.get(k) != v}
        if changed:
            self.log("settings changed from the web page:", changed)
        return {"settings": self.settings}

    def save_settings(self) -> None:
        p = self.cfg.data("settings.json")
        with open(p + ".tmp", "w") as f:
            json.dump(self.settings, f, indent=1)
        os.replace(p + ".tmp", p)

    def load_settings(self) -> None:
        p = self.cfg.data("settings.json")
        if os.path.exists(p):
            try:
                with open(p) as f:
                    saved = json.load(f)
                self.settings.update({k: v for k, v in saved.items() if k in self.settings})
                if self.settings["ack_sound"] not in sounds.ids():
                    self.settings["ack_sound"] = "chirp"
            except Exception as e:
                self.log("settings.json unreadable:", e)
        self.apply_settings()

    # ---------------------------------------------------------------- activity (charts) and history (playback)
    def record(self, rec: dict) -> None:
        try:
            self.wake_capture(rec)
        except Exception as e:
            self.log("wake capture failed:", repr(e)[:120])
        self.recs.append(rec)
        del self.recs[:-5000]
        with open(self.cfg.data("activity.jsonl"), "a") as f:
            f.write(json.dumps(rec) + "\n")

    def load_activity(self) -> None:
        p = self.cfg.data("activity.jsonl")
        if os.path.exists(p):
            with open(p) as f:
                for line in f.readlines()[-5000:]:
                    try:
                        self.recs.append(json.loads(line))
                    except ValueError:
                        pass

    def save_history(self, rid: str) -> str:
        """Keep a copy of the answer as transmitted, for playback on the web page (the last 40)."""
        os.makedirs(self.hist_dir, exist_ok=True)
        name = f"{rid}.wav"
        shutil.copyfile(self._play("reply.wav"), os.path.join(self.hist_dir, name))
        for old in sorted(os.listdir(self.hist_dir))[:-40]:
            os.remove(os.path.join(self.hist_dir, old))
        return name

    # ---------------------------------------------------------------- private captures (off by default)
    def save_demo(self, rid: str, q: np.ndarray, heard: str, text: str) -> None:
        """Demo capture: the question as received and the answer as transmitted (private; never on the web page)."""
        d = self.cfg.data("demo")
        os.makedirs(d, exist_ok=True)
        write_wav(os.path.join(d, f"{rid}-q.wav"), np.asarray(q, np.int16))
        shutil.copyfile(self._play("reply.wav"), os.path.join(d, f"{rid}-a.wav"))
        with open(os.path.join(d, "index.jsonl"), "a") as f:
            f.write(json.dumps({"id": rid, "time": time.strftime("%F %T"), "heard": heard, "answer": text}) + "\n")
        self.log("demo capture: saved", rid)

    def wake_capture(self, rec: dict) -> None:
        """Wake word training data from the air, labelled by what happened next (docs/WAKEWORD.md):
        wake = the model fired and the transcript has the wake phrase; missed = the model missed it, the transcript
        rescue caught it (the most useful ones); false_wake = the model fired, no wake phrase; near_miss = scored at
        least capture.wake_near without firing (listen before using); unverified = fired but never checked."""
        item = self._wcap.pop(rec.get("id"), None)
        if item is None or not self.settings.get("wake_capture"):
            return
        x, sr, t, score = item
        heard = rec.get("heard") or ""
        if rec.get("rescued"):
            label = "missed"
        elif rec.get("wake"):
            label = ("false_wake" if rec.get("result") == "false trigger" else
                     "wake" if self.called.search(heard) else "unverified")
        else:
            label = "near_miss"
        cap = self.cfg.capture
        n, start = len(x), 0.0
        if n > cap.wake_max_s * sr:
            if t is not None:
                a = max(0, int((t - cap.wake_max_s + 5) * sr))
                x, start = x[a:a + int(cap.wake_max_s * sr)], a / sr
            else:
                h = int(cap.wake_max_s / 2 * sr)
                x, start = np.concatenate([x[:h], np.zeros(sr // 2, np.int16), x[-h:]]), None
        d = os.path.join(self.cfg.data("wakecap"), label)
        os.makedirs(d, exist_ok=True)
        write_wav(os.path.join(d, f"{rec['id']}.wav"), np.asarray(x, np.int16), sr)
        with open(os.path.join(self.cfg.data("wakecap"), "index.jsonl"), "a") as f:
            f.write(json.dumps({"id": rec["id"], "time": time.strftime("%F %T", time.localtime(rec.get("t") or time.time())),
                                "label": label, "score": round(score, 3),
                                "wake_end_s": None if t is None or start is None else round(t - start, 2),
                                "clip_start_s": start, "secs_rx": round(n / sr, 1), "sr": sr,
                                "result": rec.get("result"), "heard": heard[:300]}) + "\n")
        for old in sorted(os.listdir(d))[:-max(1, int(cap.wake_keep))]:
            os.remove(os.path.join(d, old))
        self.log(f"wake capture: {label} ({score:.2f}) {rec['id']}")

    # ---------------------------------------------------------------- self-introductions
    def announce_text(self) -> str:
        st, a = self.settings, self.cfg.assistant
        phrase = self.cfg.wake.all_phrases()[-1]   # the newest phrase when there are several
        greet, role = str(st.get("announce_greeting") or "").strip(), str(st.get("announce_role") or "").strip()
        own = str(st.get("announce_text") or "").strip()
        ho = "Ho ho ho! Merry Christmas! " if getattr(self, "holiday", lambda: False)() else ""
        if own:   # the operator's own words, whole ("This is the repeater bot. Say Hey Iris...")
            text = ho + own.replace("{phrase}", phrase).replace("{name}", a.name)
            brief = self.extras.briefing_text() if hasattr(self, "extras") else ""
            return text + (" " + brief if brief else "")
        text = ho + ((greet + " ") if greet else "") + (
            f"I'm {a.name}" + (f", {role}" if role else "") + f". To ask me something, key up and say {phrase}, then "
            "your question: weather, news, ham radio questions, callsign lookups and more.")
        if float(st["follow_s"]) > 0:   # conversation mode: how it carries on and how to end it
            text += f" After I answer, you can keep talking without saying {phrase}. When you're done, say goodbye, {a.name}."
        sw = getattr(self, "site_weather", None)
        if st.get("announce_weather") and sw is not None:
            w = sw.line()
            if w:
                text += " " + w
        brief = self.extras.briefing_text() if hasattr(self, "extras") else ""
        if brief:
            text += " " + brief
        g = self.cfg.guard
        if g.callsign and g.windows and self.guarded() is not None:   # overnight: the callsign rule
            a0, b0 = g.windows[0]
            text += (f" Overnight, from {spoken_time(a0)} until {spoken_time(b0)}, I answer licensed stations only, "
                     "so please give your callsign with your question.")
        return text

    def holiday(self, now: float | None = None) -> bool:
        """Holiday mode: switched on, and from December 1 until Christmas Day ends (then it's off by itself)."""
        lt = time.localtime(time.time() if now is None else now)
        return bool(self.settings.get("holiday")) and lt.tm_mon == 12 and lt.tm_mday <= 25

    def on_air(self, now: float | None = None) -> bool:
        """Inside the on-air hours: on one of the chosen days and inside one of the time windows (a window may run
        past midnight; its early-morning part belongs to the day it started). Answering and self-introductions only
        happen then."""
        return window_end(self.settings.get("on_air_windows"), self.settings.get("on_air_days") or [],
                          time.time() if now is None else now) is not None

    def announce_in_schedule(self, now: float | None = None) -> bool:
        """Self-introductions follow the on-air hours (one schedule)."""
        return self.on_air(now)

    def announce_info(self) -> dict:
        last = self._announce.get("played")
        return {"text": self.announce_text(), "in_schedule": self.announce_in_schedule(),
                "last": time.strftime("%a %H:%M", time.localtime(last)) if last else None,
                "pending": bool(self._announce.get("force")),
                "weather_site": (self.cfg.station.site or "the repeater site") if self.site_weather else None}

    def announce_now(self) -> dict:
        self._announce["force"] = True
        self.log("self-introduction requested from the web page: plays at the next quiet moment")
        return {"ok": True}

    def _rx_busy(self) -> bool:
        """The node is hearing someone right now (keyed, not yet unkeyed)."""
        import glob
        try:
            fs = sorted(glob.glob(os.path.join(self.cfg.node.archive_dir, "*.txt")))
            with open(fs[-1]) as f:
                last = f.read().strip().splitlines()[-1]
            return ",RXKEY," in last + ","
        except Exception:
            return False

    def maybe_announce(self, now: float | None = None) -> bool:
        """Now and then, when the frequency has been quiet a while, introduce itself (then the ID). "Play now" on
        the web page skips the schedule but still waits for a quiet moment. Returns True if it played."""
        now = time.time() if now is None else now
        # only people end a quiet spell: the repeater's own ID doesn't
        last_rx = max([r.get("t", 0) + r.get("secs_rx", 0) for r in self.recs[-20:] if not r.get("machine")] or [0])
        if self._announce.get("force"):
            if now < self.conv["played"] + 1 or now - last_rx < 5 or self._rx_busy():
                return False
            self._announce["force"] = False
            return self._announce_play(now)
        st = self.settings
        if not st.get("announce") or self.off():
            return False
        times = st.get("announce_times") or []
        if times:   # set times of day: once each, up to ANNOUNCE_LATE_S late if the frequency was busy
            slot = last_slot(times, now)
            if slot is None or now - slot > ANNOUNCE_LATE_S or self._announce["last"] >= slot:
                return False
            if not self.announce_in_schedule(now):
                return False
        else:
            every = float(st["announce_every_min"])
            if self.cfg.guard.announce_every_min > 0 and self.guarded(now) is not None:   # overnight: further apart
                every = float(self.cfg.guard.announce_every_min)
            if now - self._announce["last"] < every * 60 or not self.announce_in_schedule(now):
                return False
        if now - max(last_rx, self.conv["played"]) < float(st["announce_quiet_min"]) * 60 or self._rx_busy():
            return False   # someone has been on recently: wait for a quiet spell
        return self._announce_play(now)

    def _announce_play(self, now: float) -> bool:
        self._announce["last"] = self._announce["played"] = now
        try:
            import glob
            f = self.spoken_clip("announce", self.announce_text())
            for old in glob.glob(self._play("announce_*.wav")):   # the weather changes it: keep only the current one
                if os.path.basename(old) != f:
                    os.remove(old)
            x, _ = read_wav(self._play(f))
            secs = 0.0
            if self.cfg.announce.chime or self.holiday():
                snd = "ack_jingle.wav" if self.holiday() else f"ack_{self.settings['ack_sound']}.wav"
                c, _ = read_wav(self._play(snd))
                self._queue(snd, len(c) / RATE)
                secs = len(c) / RATE
            secs += self.transmit(x)
            self.conv["played"] = time.time() + secs + 1.0
            self.log(f"self-introduction on the air ({secs:.1f}s)")
            return True
        except Exception as e:
            self.log("self-introduction failed:", repr(e)[:120])
            return False

    def voices(self) -> list[dict]:
        if self._voice_cache is None:
            try:
                self._voice_cache = self.backend.voices()
            except Exception:
                self._voice_cache = []
            if not self._voice_cache:
                v = self.backend.voice
                return [{"id": v, "name": v, "gender": ""}]
        return self._voice_cache

    def web_state(self) -> dict:
        from .stats import web_state
        return web_state(self)

    def usage_info(self) -> dict:
        from .usage import summary
        tr = self.cfg.tracker
        return {"local": summary(self.recs, stt_min_s=tr.min_s if self.tracker is not None else None),
                "provider": self.provider_meter.state() if self.cfg.usage.provider else [],
                "keys": self.keys.which()}

    # ---------------------------------------------------------------- main loop
    def run(self, sleep: Callable[[float], None] = time.sleep, once: bool = False) -> None:
        cfg = self.cfg
        os.makedirs(cfg.node.archive_dir, exist_ok=True)
        state = cfg.data("handled.txt")
        done: set[str] = set()
        if os.path.exists(state):
            with open(state) as f:
                done = set(f.read().replace("\x00", " ").split())   # a power cut can leave zero bytes
        self.backend.keep_ready()
        if self.stream is not None:
            self.stream.start()
        wake = ", ".join(os.path.basename(m) for m in cfg.wake.all_models()) if self.wake else "none (transcript only)"
        self.log(f"IrisRF listening on node {cfg.node.number}, backend {self.backend.name}, wake model {wake}, "
                 f"threshold {self.settings['threshold']}")
        self.extras.announce_update()
        while True:
            for key, keys, paths in archive.received(cfg.node.archive_dir, done, cfg.node.merge_gap_s):
                if any(time.time() - os.path.getmtime(p) < 0.3 for p in paths):
                    continue  # the node may still be closing a file
                unreadable = False
                for p in paths:
                    try:
                        with wave.open(p, "rb") as w:
                            w.getnframes()
                    except Exception:
                        unreadable = time.time() - os.path.getmtime(p) < 10
                if unreadable:
                    continue  # the header isn't written yet: try again shortly instead of losing it
                done.update(keys)
                with open(state, "a") as f:
                    f.write("\n".join(keys) + "\n")
                try:
                    self.handle(paths, key)
                except Exception as ex:
                    self.log("error on", key, repr(ex)[:300])
            archive.cleanup(cfg.node.archive_dir, cfg.node.keep_recordings_s, self.log)
            self.maybe_announce()
            self.maybe_clock()
            self.extras.tick()
            self.backend.keep_ready()
            if once:
                return
            sleep(0.15)
