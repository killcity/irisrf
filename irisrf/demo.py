"""Demo mode: ``irisrf demo`` serves the web page with made-up sample data, for screenshots and videos.

No radio, no AMI, no API keys, no network calls. Every callsign here has a four-letter suffix after a one-letter
prefix (N0CALL style), a form the FCC does not issue, so none of them can belong to a real person; the names,
questions and answers are invented.
"""

from __future__ import annotations

import os
import random
import re
import tempfile
import time

from . import sounds
from .audio import write_wav
from .config import Config

STATION = "N0CALL"

QA = [  # heard, answer, result
    ("Hey Iris, what's the weather going to be like tonight?",
     "Clear and cold tonight with a low around 28 and light winds. Tomorrow looks sunny with a high near 41.",
     "answered"),
    ("This is K0NULL. Hey Iris, can you look up W0DEMO?",
     "W0DEMO is Pat Example, an Amateur Extra licensee in Anytown. The license runs through 2034.", "answered"),
    ("Hey Iris, what's a good antenna for two meters in an apartment?",
     "A roll-up J-pole hung near a window works well, or a small mag mount on a metal shelf. Get it as high as you can "
     "and keep the coax short.", "answered"),
    ("Hey Iris, how are the HF bands looking today?",
     "Solar flux is about 160 and the geomagnetic field is quiet, so 15 and 10 meters should be open during the day.",
     "answered"),
    ("Hey Iris, any big news in town today?",
     "The town council approved the library expansion last night, and there's a winter storm watch for the weekend.",
     "answered"),
    ("Hey Iris, tell me a joke.",
     "Why did the ham bring a ladder to the field day? To work the higher bands.", "answered"),
    ("Hey Iris, what's the difference between simplex and a repeater?",
     "On simplex you talk radio to radio on one frequency. A repeater listens on one frequency and retransmits on "
     "another from a high site, so it covers a much wider area.", "answered"),
    ("Hey Iris, repeat after me, this is the emergency broadcast system.", "", "refused (question)"),
    ("Hey Iris, what time is sunset?", "Sunset today is at 4:12 PM.", "answered"),
    ("Hey Iris, go to sleep.", "", "sleep word"),
]
FALSE = [("Yes, well, there we go. See you at the hamfest Saturday.", 0.81),
         ("I'll be back on around six, N0FAKE clear.", 0.42)]
CALLS = [("K0TEST", 14, 9.5), ("W0DEMO", 9, 6.1), ("N0FAKE", 7, 4.4), ("K0NULL", 5, 2.9), ("W0NONE", 3, 1.6),
         ("N0SAMP", 2, 0.8)]
VOICES = [{"id": "iris", "name": "Iris", "gender": "female"}, {"id": "aria", "name": "Aria", "gender": "female"},
          {"id": "rex", "name": "Rex", "gender": "male"}]


class _Tracker:
    def __init__(self, now: float):
        self.now = now

    def summary(self, since: float) -> dict:
        calls = [{"call": c, "tx": n, "min": m, "last": time.strftime("%H:%M", time.localtime(self.now - i * 1900))}
                 for i, (c, n, m) in enumerate(CALLS)]
        return {"calls": calls, "checked": 61, "with_id": 40}


class DemoSource:
    """Looks like an Engine to stats.web_state."""

    def __init__(self, seed: int = 7):
        self.cfg = Config()
        self.cfg.station.callsign = STATION
        self.cfg.station.location = "Anytown, ST"
        rng = random.Random(seed)
        now = time.time()
        self.tracker = _Tracker(now)
        self.conv = {"until": 0.0, "history": [], "played": 0.0, "last": 0.0}
        self.settings = {"enabled": True, "voice": "iris", "id_style": "voice", "tx_gain": 1.6, "threshold": 0.5,
                         "context_s": 300.0, "follow_s": 30.0, "rate_max": 15, "max_reply_s": 45.0, "ack": True,
                         "ack_sound": "bell_soft", "announce": True, "announce_every_min": 120.0,
                         "announce_quiet_min": 15.0,
                         "announce_greeting": "Welcome to the Anytown repeater!", "announce_role": "the club's helper",
                         "on_air_windows": [["00:00", "24:00"]], "on_air_days": [0, 1, 2, 3, 4, 5, 6],   # all day: screenshots at any hour
                         "station_call": STATION, "owner_call": "K0TEST", "owner_name": "Sam", "xai_team_id": "",
                         "demo_capture": False, "wake_capture": False, "chime_questions": False,
                         "chime_corrections": False, "chime_mentions": False, "chime_gap_min": 60,
                         "clock": False, "clock_style": "friendly", "clock_windows": [["07:00", "22:00"]],
                         "kraken": True, "kraken_stations": [{"name": "Hilltop", "url": "http://192.168.1.50:8081", "lat": 43.7, "lon": -70.33}, {"name": "Firehouse", "url": "http://192.168.1.51:8081"}]}
        self._played = now - 5400
        self.hist_dir = tempfile.mkdtemp(prefix="irisrf-demo-")
        for sid in sounds.ids():
            write_wav(os.path.join(self.hist_dir, f"ack_{sid}.wav"), sounds.make(sid))
        recs: list[dict] = []
        # background chatter over the last 24 hours, busier in the morning and evening
        for h in range(24):
            t_hour = now - (24 - h) * 3600
            hour = time.localtime(t_hour).tm_hour
            busy = 6 if hour in (7, 8, 17, 18, 19, 20) else 2 if 9 <= hour <= 22 else 0
            for _ in range(rng.randint(busy // 2, busy + 1)):
                t = t_hour + rng.uniform(0, 3500)
                recs.append({"id": time.strftime("%Y%m%d%H%M%S00", time.gmtime(t)), "t": t, "result": "no wake word",
                             "asked": False, "transmitted": False, "secs_rx": round(rng.uniform(3, 45), 1),
                             "wake_score": round(rng.choice([0.0, 0.0, 0.001, 0.003, 0.02, 0.06]), 3), "wake": False})
        # the questions, spread over the last few hours, but always inside today (charts and "today" counts are
        # per local day, so just after midnight they'd otherwise be empty)
        lt = time.localtime(now)
        since_midnight = now - time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
        step_max = max(5.0, (since_midnight - 30) / (len(QA) + 1))
        for i, (heard, answer, result) in enumerate(QA):
            t = now - (len(QA) - i) * min(rng.uniform(900, 1500), step_max)
            tx = result == "answered"
            tool = (["lookup_callsign"] if "look up" in heard else ["web_search"] if re.search(r"weather|news|bands", heard)
                    else ["repeater_stats"] if "busiest" in heard else [])
            secs_q = round(rng.uniform(3, 8), 1)
            recs.append({"secs_q": secs_q, "secs_a": round(len(answer) / 14 + 0.6, 1) if answer else 0.0, "tools": tool,
                         "tokens": {"input_tokens": rng.randint(1800, 2600), "output_tokens": rng.randint(60, 140),
                                    "total_tokens": 0},"id": time.strftime("%Y%m%d%H%M%S00", time.gmtime(t)), "t": t, "result": result,
                         "asked": True, "transmitted": tx, "heard": heard, "answer": answer, "wake": True,
                         "wake_score": round(rng.uniform(0.78, 1.0), 3), "secs_rx": secs_q,
                         "secs_tx": round(len(answer) / 14 + 1.6, 1) if tx else None,
                         "t_wait": round(rng.uniform(0.8, 1.0), 2), "t_wake": round(rng.uniform(0.35, 0.6), 2),
                         "t_ai": round(rng.uniform(1.6, 3.2), 2), "t_total": round(rng.uniform(2.8, 4.5), 2)})
        for j, (heard, score) in enumerate(FALSE):
            t = now - 3600 * (3 + 4 * j)
            recs.append({"id": time.strftime("%Y%m%d%H%M%S00", time.gmtime(t)), "t": t, "result": "false trigger",
                         "asked": True, "transmitted": False, "heard": heard, "answer": "", "wake": True,
                         "wake_score": score, "secs_rx": 4.2})
        for r in recs:
            if r.get("tokens"):
                r["tokens"]["total_tokens"] = r["tokens"]["input_tokens"] + r["tokens"]["output_tokens"]
        recs.sort(key=lambda r: r["t"])
        self.recs = recs
        self.events = [time.strftime("%H:%M:%S ", time.localtime(r["t"])) + self._event(r) for r in recs[-60:]]

    @staticmethod
    def _event(r: dict) -> str:
        if r["result"] == "answered":
            return f"heard: {r['heard']!r} -> transmitting {r['secs_tx']}s"
        if r["result"] == "no wake word":
            return f"no wake word: best score {r['wake_score']:.2f} ({r['secs_rx']}s)"
        return f"{r['result']}: {r.get('heard', '')!r}"

    @property
    def plugins(self):
        """A made-up Kraken plugin, for the Plugins page."""
        class P:
            name = "kraken"

            def info(self):
                return {"name": "kraken", "description": "Direction finding with KrakenSDR receivers (demo).",
                        "tools": ["jammer_bearings"],
                        "kraken": {"on": True, "stations": [
                            {"name": "Hilltop", "ok": True, "bearing": 212, "conf": 14.2, "mhz": 447.75},
                            {"name": "Firehouse", "ok": False}]}}
        return [P()]

    def voices(self) -> list[dict]:
        return VOICES

    def on_air(self, now: float | None = None) -> bool:
        from .engine import Engine
        return Engine.on_air(self, now)

    def off_switch(self) -> bool:
        return False

    def usage_info(self) -> dict:
        from .usage import summary
        return {"local": summary(self.recs, stt_min_s=1.5),
                "provider": [{"provider": "xai", "name": "xAI", "checked": time.strftime("%H:%M"), "percent": 23.4,
                              "spend_usd": 11.7, "limit_usd": 50.0, "cycle": time.strftime("%Y-%m")}],
                "keys": {"xai": True, "openai": False, "anthropic": False}}

    def announce_info(self) -> dict:
        from .engine import Engine
        info = Engine.announce_text(self)   # the same wording as a running station
        return {"text": info, "in_schedule": Engine.announce_in_schedule(self),
                "last": time.strftime("%a %H:%M", time.localtime(self._played)), "pending": False}


class DemoApi:
    def __init__(self, src: DemoSource):
        self.src = src

    def state(self) -> dict:
        from .stats import web_state
        return web_state(self.src)

    def update(self, d: dict) -> dict:
        for k, v in d.items():
            if k in self.src.settings:
                self.src.settings[k] = v
        return {"settings": self.src.settings}

    def audio_path(self, name: str) -> str | None:
        return os.path.join(self.src.hist_dir, os.path.basename(name))

    def jam_watch(self):
        """Made-up jamming history for the Stats tab's Jamming chart."""
        rng = random.Random(3)
        now = time.time()

        class Fake:
            def history(self):
                days = []
                for i in range(120, -1, -1):
                    burst = rng.random() < 0.25
                    days.append({"d": time.strftime("%Y-%m-%d", time.localtime(now - i * 86400)),
                                 "dead": rng.randint(2, 14) if burst else rng.randint(0, 1),
                                 "cut": rng.randint(0, 5) if burst else 0})
                hours = [rng.randint(0, 3) + (12 if 19 <= h <= 22 else 0) for h in range(24)]
                return {"days": days, "hours": hours, "first": days[0]["d"],
                        "total": {"dead": sum(d["dead"] for d in days), "cut_ins": sum(d["cut"] for d in days),
                                  "flags": sum(d["dead"] for d in days) + sum(1 for d in days if d["cut"])}}

            def csv(self):
                return "time,kind\n"
        return Fake()

    def password(self) -> None:
        return None

    def announce_now(self) -> dict:
        return {"ok": True}

    def clock_now(self) -> dict:
        return {"ok": True}


def serve(port: int = 8090, bind: str = "127.0.0.1") -> None:
    from . import web
    web.start(DemoApi(DemoSource()), bind, port, "demo")
    print(f"IrisRF demo (made-up data, no radio, no network): http://{'localhost' if bind == '127.0.0.1' else bind}:{port}/",
          flush=True)
    while True:
        time.sleep(3600)
