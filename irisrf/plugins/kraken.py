"""Direction finding with KrakenSDR receivers, for jammer watch (plugin ``kraken``).

    [plugins.kraken]
    enabled = true      # then switch it on and list the receivers on the web page (Settings, Plugins)

Each KrakenSDR running the krakensdr_doa software publishes its latest bearing as CSV at
``http://<host>:8081/DOA_value.html`` (the "Kraken App" output format). While switched on (``kraken`` setting), this
polls every configured station about once a second and keeps the last few minutes of readings. When jammer watch
flags a key-up, :meth:`Kraken.bearings` gives each station's bearing over that key-up (the circular mean of its
readings above ``MIN_CONF``), and :func:`fix` crosses two or more bearing lines into an estimated position.

The receivers must listen on the repeater's *input* frequency: on the output they would only find the repeater.

CSV line (one per VFO), fields used: 0 epoch ms, 1 bearing (degrees, compass), 2 confidence (0-99), 3 power (dB),
4 frequency (Hz), 7 station id, 8 latitude, 9 longitude. A station's position in the settings wins over the one it
reports (a fixed station without GPS reports 0, 0).
"""
from __future__ import annotations

import math
import re
import threading
import time
import urllib.request
from typing import Any

from ..functions import Tool
from . import Plugin

POLL_S = 1.0
KEEP_S = 600
MIN_CONF = 2.0                     # readings below this confidence are ignored
URL = re.compile(r"https?://[A-Za-z0-9.-]+(:\d{1,5})?/?")


def parse(text: str) -> list[dict]:
    """The DOA_value.html CSV -> one reading per VFO line (lines that don't parse are skipped)."""
    out = []
    for line in text.strip().splitlines():
        f = [x.strip() for x in line.split(",")]
        if len(f) < 5:
            continue
        try:
            r = {"t": float(f[0]) / 1000.0, "bearing": float(f[1]) % 360, "conf": float(f[2]),
                 "power": float(f[3]), "hz": float(f[4])}
        except ValueError:
            continue
        if len(f) > 9:
            r["id"] = f[7]
            try:
                lat, lon = float(f[8]), float(f[9])
                if abs(lat) > 0.01 or abs(lon) > 0.01:
                    r["lat"], r["lon"] = lat, lon
            except ValueError:
                pass
        out.append(r)
    return out


def circ_mean(degs: list[float], weights: list[float] | None = None) -> tuple[float, float]:
    """Circular mean of bearings -> (bearing, spread 0..1 where 1 means all agree)."""
    w = weights or [1.0] * len(degs)
    s = sum(wi * math.sin(math.radians(d)) for d, wi in zip(degs, w, strict=True))
    c = sum(wi * math.cos(math.radians(d)) for d, wi in zip(degs, w, strict=True))
    tot = sum(w) or 1.0
    return (math.degrees(math.atan2(s, c)) % 360, math.hypot(s, c) / tot)


def fix(lines: list[dict]) -> dict | None:
    """Two or more bearing lines {lat, lon, bearing} -> the mean of their pairwise crossings ahead of both stations
    (a flat local projection: fine over a few tens of kilometres)."""
    ls = [x for x in lines if "lat" in x and "lon" in x]
    if len(ls) < 2:
        return None
    lat0 = sum(x["lat"] for x in ls) / len(ls)
    k = math.cos(math.radians(lat0))
    xy = lambda la, lo: ((lo) * 111.32 * k, la * 110.57)   # noqa: E731  km
    pts = []
    for i in range(len(ls)):
        for j in range(i + 1, len(ls)):
            (x1, y1), (x2, y2) = xy(ls[i]["lat"], ls[i]["lon"]), xy(ls[j]["lat"], ls[j]["lon"])
            a1, a2 = math.radians(ls[i]["bearing"]), math.radians(ls[j]["bearing"])
            d1, d2 = (math.sin(a1), math.cos(a1)), (math.sin(a2), math.cos(a2))
            den = d1[0] * d2[1] - d1[1] * d2[0]
            if abs(den) < 0.05:              # nearly parallel: no useful crossing
                continue
            t1 = ((x2 - x1) * d2[1] - (y2 - y1) * d2[0]) / den
            t2 = ((x2 - x1) * d1[1] - (y2 - y1) * d1[0]) / den
            if t1 <= 0 or t2 <= 0 or t1 > 80 or t2 > 80:
                continue
            pts.append((x1 + t1 * d1[0], y1 + t1 * d1[1]))
    if not pts:
        return None
    x, y = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    return {"lat": round(y / 110.57, 5), "lon": round(x / (111.32 * k), 5), "crossings": len(pts)}


def check_stations(v) -> list[dict]:
    """The ``kraken_stations`` setting from the web page -> a clean list (raises ValueError on bad input)."""
    out = []
    for s in list(v)[:8]:
        name = re.sub(r"[^\w .-]", "", str(s.get("name", ""))).strip()[:24] or f"Station {len(out) + 1}"
        url = str(s.get("url", "")).strip().rstrip("/")
        if not URL.fullmatch(url + "/"):
            raise ValueError(f"{url or 'that'} isn't a KrakenSDR address like http://192.168.1.50:8081")
        st = {"name": name, "url": url}
        if str(s.get("lat", "")).strip() or str(s.get("lon", "")).strip():
            lat, lon = float(s.get("lat")), float(s.get("lon"))
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("latitude or longitude out of range")
            st["lat"], st["lon"] = lat, lon
        out.append(st)
    return out


class Kraken:
    def __init__(self, settings: dict, log=lambda *a: None, fetch=None):
        self.settings = settings            # the engine's live settings dict
        self.log = log
        self.fetch = fetch or self._fetch
        self.buf: dict[str, list[dict]] = {}
        self.status: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def _fetch(url: str) -> str:
        with urllib.request.urlopen(url + "/DOA_value.html", timeout=2) as r:   # noqa: S310 (http by design, LAN)
            return r.read(200_000).decode("utf-8", "replace")

    def on(self) -> bool:
        return bool(self.settings.get("kraken")) and bool(self.settings.get("kraken_stations"))

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="kraken", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(POLL_S):
            if self.on():
                self.poll_once()

    def poll_once(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        for st in list(self.settings.get("kraken_stations") or []):
            name = st["name"]
            try:
                rs = parse(self.fetch(st["url"]))
            except Exception as e:
                if self.status.get(name, {}).get("ok", True):
                    self.log(f"kraken: {name} not answering: {repr(e)[:80]}")
                self.status[name] = {"ok": False, "seen": self.status.get(name, {}).get("seen")}
                continue
            if not rs:
                continue
            r = max(rs, key=lambda x: x["conf"])          # the strongest VFO
            r["at"] = now
            with self._lock:
                b = self.buf.setdefault(name, [])
                b.append(r)
                while b and b[0]["at"] < now - KEEP_S:
                    b.pop(0)
            self.status[name] = {"ok": True, "seen": now, "bearing": round(r["bearing"]), "conf": r["conf"],
                                 "mhz": round(r["hz"] / 1e6, 4)}

    def bearings(self, t0: float, t1: float) -> list[dict]:
        """Each station's bearing over a key-up from t0 to t1 (epoch seconds)."""
        out = []
        for st in list(self.settings.get("kraken_stations") or []):
            with self._lock:
                rs = [r for r in self.buf.get(st["name"], []) if t0 - 0.5 <= r["at"] <= t1 + 1.5
                      and r["conf"] >= MIN_CONF]
            if not rs:
                continue
            brg, agree = circ_mean([r["bearing"] for r in rs], [r["conf"] for r in rs])
            line = {"station": st["name"], "bearing": round(brg), "agree": round(agree, 2), "n": len(rs),
                    "conf": round(max(r["conf"] for r in rs), 1)}
            pos = st if "lat" in st else next((r for r in rs if "lat" in r), None)
            if pos:
                line["lat"], line["lon"] = pos["lat"], pos["lon"]
            out.append(line)
        return out

    def take(self, t0: float, t1: float) -> dict | None:
        """For a flagged key-up: {"df": bearings, "fix": crossing} or None when nothing was heard."""
        if not self.on():
            return None
        df = self.bearings(t0, t1)
        if not df:
            return None
        res = {"df": df}
        f = fix(df)
        if f:
            res["fix"] = f
        return res

    def state(self) -> dict:
        return {"on": self.on(), "stations": [{"name": s["name"], **self.status.get(s["name"], {})}
                                              for s in self.settings.get("kraken_stations") or []]}


class _Live:
    """The engine's settings, read when needed."""

    def __init__(self, engine: Any):
        self.engine = engine

    def get(self, k: str, default=None):
        return (getattr(self.engine, "settings", None) or {}).get(k, default)


class KrakenPlugin(Plugin):
    name = "kraken"
    description = ("Direction finding with KrakenSDR receivers: a bearing from each receiver on every key-up jammer "
                   "watch flags, and a crossing point from two or more.")

    def __init__(self, engine: Any, options: dict[str, Any]):
        super().__init__(engine, options)
        self.kraken = Kraken(_Live(engine), log=engine.log)   # plugins load before the engine's settings exist
        self.kraken.start()

    def tools(self) -> list[Tool]:
        def run(args: dict) -> dict:
            if not self.kraken.on():
                return {"note": "Direction finding is switched off or has no receivers. Say so plainly."}
            jam = getattr(self.engine, "jam", None)
            recs = [r for r in (jam.records(time.time() - 7 * 86400) if jam else []) if r.get("df")][-5:]
            return {"receivers": self.kraken.state()["stations"],
                    "recent_bearings": [{"when": time.strftime("%a %H:%M", time.localtime(r["t"])),
                                         "kind": r["kind"], "bearings": [{"from": d["station"],
                                                                          "degrees": d["bearing"]} for d in r["df"]],
                                         "estimated_position": r.get("fix")} for r in recs],
                    "note": "Real measurements only. Give bearings in degrees and the compass direction. Never "
                            "guess who it is."}
        return [Tool("jammer_bearings", "Direction-finding bearings (KrakenSDR) taken on recent jamming key-ups, "
                     "and the receivers' status. For \"which way is the jammer?\".",
                     {"type": "object", "properties": {}, "required": []}, run)]

    def instructions(self) -> str:
        return "- jammer_bearings: only report bearings it returns; never invent a location or accuse anyone."

    def info(self) -> dict:
        return {**super().info(), "kraken": self.kraken.state()}
