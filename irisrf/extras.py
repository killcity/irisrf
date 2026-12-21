"""Extras, each switched on or off on the web page (Settings, Extras):

* ``wx_alerts``: National Weather Service warnings for the station's ``coords`` (api.weather.gov, US only), read on
  the air once each, at the first quiet moment, as soon as they're issued. Only warnings and Severe / Extreme alerts.
* ``band_tool``: "how are the bands?": solar flux, K index and N0NBH's calculated HF band conditions (hamqsl.com).
* ``sat_tool``: "when's the next ISS pass?": passes over the station (CelesTrak elements, SGP4; needs the ``sats``
  extra). ``sat_headsup``: a short heads-up on the air before a high ISS pass, in the on-air hours.
* ``spots_tool``: "anyone activating parks?": Parks on the Air spots (api.pota.app), nearby states first.
* ``net_helper``: "who's checked in?": the stations that clearly IDed since the net began (the callsign log).
* ``briefing``: the morning self-introduction also gives the band conditions and the day's best ISS pass.

Every fetch is cached and any failure just leaves the extra out: nothing here can stop the assistant.
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET

from .functions import Tool
from .weather import UA, parse_coords

SETTINGS = ("wx_alerts", "band_tool", "sat_tool", "sat_headsup", "spots_tool", "net_helper", "briefing")
ALERTS_EVERY_S = 120
HEADSUP_MIN = 10           # minutes before the pass
HEADSUP_MIN_EL = 40        # degrees: only high passes
NEARBY = ("US-ME", "US-NH", "US-MA", "US-VT", "US-RI", "US-CT", "US-NY", "CA-QC", "CA-NB")
OFF = {"note": "That's switched off on this node: say so in a few words."}

# What the assistant says after an update (``announce_updates``): one or two short spoken sentences per version.
# ``jam_warning``: said when a jamming episode starts (at most every JAM_WARN_GAP_S). Only what's true today.
JAM_WARNING = ("Notice to all stations: interference on this repeater is now logged automatically, with the exact "
               "time and audio of every key-up, and direction finding is being set up.")
JAM_WARN_GAP_S = 2 * 3600

WHATS_NEW = {
    "0.1.48": "I now work with KrakenSDR direction-finding receivers. Once they're on the air, every jamming key-up "
              "gets a bearing from each receiver, logged with its time and audio, and two receivers together show "
              "where it's coming from.",
    "0.1.45": "One more thing. Interference on this repeater is now logged automatically, with the exact time and "
              "audio of every key-up, and direction finding is being set up.",
    "0.1.44": "Here's what's new. I read National Weather Service warnings for us as soon as they're issued. "
              "Ask me how the bands are, and I'll give you the solar flux, K index and which HF bands are open. Ask "
              "when the space station or a ham satellite passes over, and I'll call out high ISS passes ten minutes "
              "ahead. Ask who's activating parks on the air. Net control can ask me how many check-ins we have. And "
              "my morning announcement now has band conditions and the best space station pass of the day. Just say "
              "Hey Iris, and ask.",
}


def spoken_version(v: str) -> str:
    return " point ".join(v.split("."))


def _get(url: str, timeout: float = 8, accept: str = "application/json") -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def spoken_clock(t: float, now: float | None = None) -> str:
    """ "7:42 PM", with "tomorrow" or the weekday when it isn't today."""
    lt, today = time.localtime(t), time.localtime(time.time() if now is None else now)
    s = time.strftime("%I:%M %p", lt).lstrip("0")
    if lt.tm_yday == today.tm_yday and lt.tm_year == today.tm_year:
        return s
    if (lt.tm_yday - today.tm_yday) % 366 == 1:
        return s + " tomorrow"
    return s + " " + time.strftime("%A", lt)


COMPASS = ("north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest")


def compass(az: float) -> str:
    return COMPASS[int((az % 360) / 45 + 0.5) % 8]


# ---------------------------------------------------------------- satellites (SGP4)
def gmst(jd: float) -> float:
    """Greenwich mean sidereal time, radians (IAU 1982), from a UT1 Julian date."""
    t = (jd - 2451545.0) / 36525.0
    s = 67310.54841 + (876600 * 3600 + 8640184.812866) * t + 0.093104 * t * t - 6.2e-6 * t ** 3
    return math.radians((s % 86400) / 240.0)


def look(r_teme: tuple, jd: float, lat: float, lon: float, h_km: float = 0.1) -> tuple[float, float]:
    """(elevation, azimuth) in degrees of a TEME position (km) seen from lat / lon (degrees)."""
    g = gmst(jd)
    x, y, z = r_teme
    xe, ye = x * math.cos(g) + y * math.sin(g), -x * math.sin(g) + y * math.cos(g)
    la, lo = math.radians(lat), math.radians(lon)
    a, f = 6378.137, 1 / 298.257223563
    e2 = f * (2 - f)
    n = a / math.sqrt(1 - e2 * math.sin(la) ** 2)
    ox, oy, oz = ((n + h_km) * math.cos(la) * math.cos(lo), (n + h_km) * math.cos(la) * math.sin(lo),
                  (n * (1 - e2) + h_km) * math.sin(la))
    dx, dy, dz = xe - ox, ye - oy, z - oz
    s = math.sin(la) * math.cos(lo) * dx + math.sin(la) * math.sin(lo) * dy - math.cos(la) * dz
    e = -math.sin(lo) * dx + math.cos(lo) * dy
    u = math.cos(la) * math.cos(lo) * dx + math.cos(la) * math.sin(lo) * dy + math.sin(la) * dz
    el = math.degrees(math.atan2(u, math.hypot(s, e)))
    az = (math.degrees(math.atan2(e, -s)) + 360) % 360
    return el, az


def passes(sat, lat: float, lon: float, start: float, hours: float = 24, min_el: float = 10,
           step_s: float = 30) -> list[dict]:
    """Passes of an sgp4 Satrec over lat / lon from ``start`` (epoch seconds): rise, top and set times, the top
    elevation, the directions it rises and sets in. Only passes whose top is at least ``min_el``."""
    out, cur = [], None
    t = start
    while t < start + hours * 3600:
        jd = t / 86400.0 + 2440587.5
        err, r, _ = sat.sgp4(math.floor(jd - 0.5) + 0.5, jd - (math.floor(jd - 0.5) + 0.5))
        if err == 0:
            el, az = look(r, jd, lat, lon)
            if el > 0 and cur is None:
                cur = {"rise": t, "rise_az": az, "top": t, "top_el": el}
            elif el > 0:
                if el > cur["top_el"]:
                    cur.update(top=t, top_el=el)
                cur.update(set=t, set_az=az)
            elif cur is not None:
                cur.setdefault("set", t)
                cur.setdefault("set_az", az)
                if cur["top_el"] >= min_el:
                    out.append(cur)
                cur = None
        t += step_s
    return out


class Extras:
    def __init__(self, engine):
        self.e = engine
        self.coords = parse_coords(engine.cfg.station.coords)
        self._cache: dict[str, tuple[float, object]] = {}
        self._lock = threading.Lock()
        self._alerts_t = 0.0
        self._said = False
        self._queue: list[tuple[str, str]] = []      # (what, text) waiting for a quiet moment
        self._headsup_done: set[int] = set()
        self._seen_path = engine.cfg.data("alerts-seen.json")

    def on(self, k: str) -> bool:
        return bool(self.e.settings.get(k))

    def _cached(self, key: str, ttl: float, fetch):
        now = time.time()
        with self._lock:
            hit = self._cache.get(key)
            if hit and now - hit[0] < ttl:
                return hit[1]
        val = fetch()
        with self._lock:
            self._cache[key] = (now, val)
        return val

    # ---------------------------------------------------------------- band conditions
    def band_data(self) -> dict:
        def fetch():
            root = ET.fromstring(_get("https://www.hamqsl.com/solarxml.php", accept="application/xml"))
            sd = root.find("solardata")
            txt = lambda k: (sd.findtext(k) or "").strip()   # noqa: E731
            bands = {}
            for b in sd.iter("band"):
                bands.setdefault(b.get("name"), {})[b.get("time")] = (b.text or "").strip()
            vhf = {f'{p.get("name")} {p.get("location")}': (p.text or "").strip() for p in sd.iter("phenomenon")}
            return {"solar_flux": txt("solarflux"), "k_index": txt("kindex"), "a_index": txt("aindex"),
                    "sunspots": txt("sunspots"), "xray": txt("xray"), "geomagnetic": txt("geomagfield"),
                    "noise": txt("signalnoise"), "aurora": txt("aurora"), "updated": txt("updated"),
                    "hf_bands": bands, "six_meter_es_north_america": vhf.get("E-Skip north_america", ""),
                    "vhf_aurora": vhf.get("vhf-aurora northern_hemi", ""), "source": "N0NBH, hamqsl.com"}
        return self._cached("band", 1800, fetch)

    def band(self, args: dict | None = None) -> dict:
        if not self.on("band_tool"):
            return OFF
        try:
            d = dict(self.band_data())
        except Exception as e:
            return {"error": f"band conditions unavailable just now ({type(e).__name__})"}
        hour = time.localtime().tm_hour
        d["now_is"] = "day" if 7 <= hour < 18 else "night"
        d["how_to_answer"] = ("Two or three spoken sentences: the solar flux and K index, then which HF bands look "
                              "good or poor right now (day or night), and six meters if it's open. Don't read it all.")
        return d

    def band_line(self) -> str:
        try:
            d = self.band_data()
        except Exception:
            return ""
        good = [n for n, t in d["hf_bands"].items() if t.get("day") == "Good"]
        fair = [n for n, t in d["hf_bands"].items() if t.get("day") == "Fair"]
        say = lambda ns: " and ".join(n.replace("m-", " to ").replace("m", " meters") for n in ns)   # noqa: E731
        line = f"Band conditions: solar flux {d['solar_flux']}, K index {d['k_index']}."
        if good:
            line += f" {say(good)} look good today."
        elif fair:
            line += f" {say(fair)} look fair today."
        else:
            line += " HF looks poor today."
        return line

    # ---------------------------------------------------------------- satellites
    def _sats(self) -> dict:
        def fetch():
            from sgp4.api import Satrec
            txt = _get("https://celestrak.org/NORAD/elements/gp.php?GROUP=amateur&FORMAT=tle",
                       accept="text/plain").decode("ascii", "replace")
            lines = [x.rstrip() for x in txt.splitlines() if x.strip()]
            out = {}
            for i in range(0, len(lines) - 2, 3):
                if lines[i + 1].startswith("1 ") and lines[i + 2].startswith("2 "):
                    out[lines[i].strip()] = Satrec.twoline2rv(lines[i + 1], lines[i + 2])
            return out
        return self._cached("tle", 12 * 3600, fetch)

    def _find(self, name: str):
        sats = self._sats()
        want = re.sub(r"[^A-Z0-9]", "", (name or "ISS").upper()) or "ISS"
        if want in ("ISS", "SPACESTATION", "INTERNATIONALSPACESTATION"):
            want = "ISSZARYA"
        for n, s in sats.items():
            if re.sub(r"[^A-Z0-9]", "", n.upper()).startswith(want):
                return n, s
        for n, s in sats.items():
            if want in re.sub(r"[^A-Z0-9]", "", n.upper()):
                return n, s
        return None, None

    def sat_passes(self, args: dict | None = None) -> dict:
        if not self.on("sat_tool"):
            return OFF
        if self.coords is None:
            return {"error": "no station coordinates set ([station] coords)"}
        args = args or {}
        try:
            name, sat = self._find(args.get("satellite") or "ISS")
        except ImportError:
            return {"error": "satellite predictions need the sgp4 package on this node"}
        except Exception as e:
            return {"error": f"satellite data unavailable just now ({type(e).__name__})"}
        if sat is None:
            return {"error": f"no amateur satellite called {args.get('satellite')} in CelesTrak's list"}
        now = time.time()
        ps = passes(sat, *self.coords, now, hours=36, min_el=float(args.get("min_elevation") or 10))
        out = [{"rises": spoken_clock(p["rise"], now), "in_the": compass(p["rise_az"]),
                "highest_degrees": round(p["top_el"]), "sets_in_the": compass(p["set_az"]),
                "minutes": round((p["set"] - p["rise"]) / 60)} for p in ps[:int(args.get("count") or 3)]]
        return {"satellite": name, "passes": out,
                "how_to_answer": "Say the next pass or two: when it rises, from which direction, how high it gets. "
                                 "Over 40 degrees is a good pass for a handheld."}

    def best_iss_today(self) -> str:
        if self.coords is None:
            return ""
        try:
            _, sat = self._find("ISS")
            now = time.time()
            end = time.mktime(time.localtime(now)[:3] + (23, 59, 0, 0, 0, -1))
            ps = [p for p in passes(sat, *self.coords, now, hours=(end - now) / 3600, min_el=30)]
        except Exception:
            return ""
        if not ps:
            return ""
        p = max(ps, key=lambda p: p["top_el"])
        return (f"The best space station pass today is at {spoken_clock(p['rise'])}, rising in the "
                f"{compass(p['rise_az'])} to {round(p['top_el'])} degrees.")

    def _headsup(self, now: float) -> None:
        if not self.on("sat_headsup") or self.coords is None or not self.e.on_air(now) or self.e.guarded(now):
            return
        try:
            _, sat = self._find("ISS")
            ps = passes(sat, *self.coords, now, hours=0.5, min_el=HEADSUP_MIN_EL)
        except Exception:
            return
        for p in ps:
            key = int(p["rise"] // 600)
            lead = (p["rise"] - now) / 60
            if 0 < lead <= HEADSUP_MIN + 1 and key not in self._headsup_done:
                self._headsup_done.add(key)
                self._queue.append(("satellite heads-up", (
                    f"Heads up: the International Space Station rises in about {round(lead)} minutes in the "
                    f"{compass(p['rise_az'])}, reaching {round(p['top_el'])} degrees. Listen on one four five point "
                    "eight zero zero.")))

    # ---------------------------------------------------------------- weather alerts
    def _seen(self) -> dict:
        try:
            with open(self._seen_path) as f:
                return json.load(f)
        except Exception:
            return {}

    def _poll_alerts(self) -> None:
        if self.coords is None:
            return
        try:
            lat, lon = self.coords
            d = json.loads(_get(f"https://api.weather.gov/alerts/active?point={lat:.4f},{lon:.4f}",
                                accept="application/geo+json"))
        except Exception as e:
            self.e.log(f"weather alerts: couldn't fetch ({type(e).__name__})")
            return
        seen, now, new = self._seen(), time.time(), []
        for f in d.get("features", []):
            p = f.get("properties", {})
            aid, event = p.get("id") or f.get("id"), p.get("event", "")
            if not aid or aid in seen or p.get("status") != "Actual" or p.get("messageType") == "Cancel":
                continue
            seen[aid] = now
            if "Warning" in event or p.get("severity") in ("Severe", "Extreme"):
                new.append(self.alert_text(p))
        seen = {k: v for k, v in seen.items() if now - v < 7 * 86400}
        tmp = self._seen_path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(seen, fh)
        os.replace(tmp, self._seen_path)
        for t in new:
            self.e.log(f"weather alert queued: {t[:100]}")
            self._queue.append(("weather alert", t))

    @staticmethod
    def alert_text(p: dict) -> str:
        areas = [a.strip() for a in (p.get("areaDesc") or "").split(";") if a.strip()]
        where = ", ".join(areas[:3]) + (" and nearby" if len(areas) > 3 else "")
        until = ""
        for k in ("ends", "expires"):
            if p.get(k):
                try:
                    from datetime import datetime
                    until = " until " + spoken_clock(datetime.fromisoformat(p[k]).timestamp())
                except ValueError:
                    pass
                break
        text = f"Weather alert from the National Weather Service: {p.get('event', 'an alert')} for {where}{until}."
        ins = " ".join((p.get("instruction") or "").split())
        if ins:
            first = re.split(r"(?<=[.!])\s", ins)[0]
            if len(first) < 200:
                text += " " + first
        return text

    # ---------------------------------------------------------------- POTA
    def spots(self, args: dict | None = None) -> dict:
        if not self.on("spots_tool"):
            return OFF
        try:
            d = self._cached("pota", 120, lambda: json.loads(_get("https://api.pota.app/spot/activator")))
        except Exception as e:
            return {"error": f"POTA spots unavailable just now ({type(e).__name__})"}
        where = (args or {}).get("state")
        want = tuple(f"US-{where.upper()}" for _ in [0]) if where and len(where) == 2 else NEARBY
        near = [s for s in d if any(x in (s.get("locationDesc") or "") for x in want)]

        def item(s):
            try:
                mhz = f"{float(s['frequency']) / 1000:.3f}"
            except (TypeError, ValueError):
                mhz = s.get("frequency")
            return {"callsign": s.get("activator"), "park": s.get("name"), "where": s.get("locationDesc"),
                    "mhz": mhz, "mode": s.get("mode")}
        return {"activators_on_now": len(d), "nearby": [item(s) for s in near[:8]],
                "elsewhere_examples": [item(s) for s in d if s not in near][:4],
                "how_to_answer": "How many are on, then the nearby ones (callsign, park, frequency, mode) in a sentence "
                                 "or two. Callsigns letter by letter in phonetics is too long: just say them."}

    # ---------------------------------------------------------------- net helper
    def checkins(self, args: dict | None = None) -> dict:
        if not self.on("net_helper"):
            return OFF
        tr = self.e.tracker
        if tr is None:
            return {"error": "no callsign log on this node"}
        mins = float((args or {}).get("minutes") or 60)
        since = time.time() - max(5.0, min(mins, 240.0)) * 60
        with tr.lock:
            rs = [r for r in tr.recs if r["t"] >= since and r.get("speaker") and r.get("ided", True)]
        order: list[str] = []
        for r in rs:
            if r["speaker"] not in order:
                order.append(r["speaker"])
        return {"minutes": round(mins), "checked_in": len(order), "callsigns": order,
                "how_to_answer": "Say how many stations have checked in and read the callsigns plainly. You only "
                                 "report the count; net control runs the net. Callsigns are from speech, so say "
                                 "they're approximate if asked."}

    # ---------------------------------------------------------------- briefing
    def briefing_text(self) -> str:
        if not self.on("briefing") or time.localtime().tm_hour >= 11:
            return ""
        parts = [self.band_line(), self.best_iss_today()]
        return " ".join(p for p in parts if p)

    # ---------------------------------------------------------------- jamming
    def jam_detected(self, now: float | None = None) -> None:
        """A flagged key-up (jammer watch): the warning, if switched on and not said in the last JAM_WARN_GAP_S."""
        now = time.time() if now is None else now
        if not self.on("jam_warning") or now - getattr(self, "_jam_warned", -1e12) < JAM_WARN_GAP_S:
            return
        self._jam_warned = now
        if not any(w == "jammer warning" for w, _ in self._queue):
            self._queue.append(("jammer warning", JAM_WARNING))

    # ---------------------------------------------------------------- after an update
    def announce_update(self) -> None:
        """Once per new version, at the first quiet moment: the version and what's new (``announce_updates``)."""
        from . import __version__
        p = self.e.cfg.data("version.txt")
        try:
            with open(p) as f:
                last = f.read().strip()
        except OSError:
            last = ""
        if last == __version__:
            return
        with open(p, "w") as f:
            f.write(__version__)
        if not last or not self.on("announce_updates") or not WHATS_NEW.get(__version__):
            return                       # nothing to tell the air (a fix, or a change on the web page only)
        name = self.e.cfg.assistant.name
        text = f"{name} here: I've just been updated to version {spoken_version(__version__)}."
        if WHATS_NEW.get(__version__):
            text += " " + WHATS_NEW[__version__]
        self._queue.append(("update announcement", text))

    # ---------------------------------------------------------------- the main loop's tick
    def tick(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        if self.on("wx_alerts") and now - self._alerts_t >= ALERTS_EVERY_S:
            self._alerts_t = now
            threading.Thread(target=self._poll_alerts, daemon=True).start()
        if self.on("sat_headsup") and int(now) % 60 < 1:
            threading.Thread(target=self._headsup, args=(now,), daemon=True).start()
        if self._queue and not self._said:
            self._maybe_say(now)

    def _maybe_say(self, now: float) -> None:
        e = self.e
        if e.off():
            self._queue.clear()
            return
        last_rx = max([r.get("t", 0) + r.get("secs_rx", 0) for r in e.recs[-20:] if not r.get("machine")] or [0])
        if now - last_rx < 8 or e._rx_busy() or now < e.conv["until"] or now < e.conv["played"] + 3:
            return
        what, text = self._queue.pop(0)
        self._said = True
        threading.Thread(target=self._say, args=(what, text), daemon=True).start()

    def _say(self, what: str, text: str) -> None:
        e = self.e
        try:
            from .audio import RATE, read_wav, write_wav
            jolly = what not in ("weather alert", "jammer warning") and e.holiday()
            if jolly:
                text = "Ho ho ho! " + text
            x = e.backend.speak(text)
            write_wav(e._play("extra.wav"), x)
            if e._rx_busy():
                self._queue.insert(0, (what, text))
                return
            secs = 0.0
            if jolly:
                c, _ = read_wav(e._play("ack_jingle.wav"))
                e._queue("ack_jingle.wav", len(c) / RATE)
                secs = len(c) / RATE
            secs += e.transmit(read_wav(e._play("extra.wav"))[0])
            e.conv["played"] = time.time() + secs + 1.0
            e.log(f"{what} on the air ({secs:.1f}s): {text!r}")
        except Exception as ex:
            e.log(f"{what} failed:", repr(ex)[:120])
        finally:
            self._said = False

    # ---------------------------------------------------------------- tools
    def tools(self) -> list[Tool]:
        return [
            Tool("band_conditions", "HF and VHF band conditions now (\"how are the bands?\", \"is ten meters open?\", "
                 "\"what's the solar flux?\"): solar flux, K index, calculated HF conditions day and night, six meter "
                 "sporadic E.", {"type": "object", "properties": {}}, self.band),
            Tool("satellite_passes", "When an amateur satellite passes over the station (\"when's the next ISS pass?\", "
                 "\"is SO-50 coming over?\"): rise time, direction and top elevation.",
                 {"type": "object", "properties": {
                     "satellite": {"type": "string", "description": "e.g. ISS, SO-50, AO-91; ISS if not said"},
                     "count": {"type": "integer", "description": "how many passes, default 3"}}, "required": []},
                 self.sat_passes),
            Tool("pota_spots", "Parks on the Air activators on the air right now (\"anyone activating a park?\"), "
                 "nearby states first.", {"type": "object", "properties": {
                     "state": {"type": "string", "description": "two-letter US state to look at, e.g. ME; default "
                                                                "New England and nearby"}}, "required": []},
                 self.spots),
            Tool("net_checkins", "During a net: which stations have checked in so far and how many (\"Iris, how many "
                 "check-ins?\"), from the callsigns heard IDing. Report only; never run the net.",
                 {"type": "object", "properties": {
                     "minutes": {"type": "number", "description": "since how many minutes ago the net began; 60 if "
                                                                  "not said"}}, "required": []},
                 self.checkins),
        ]
