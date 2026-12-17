"""The forecast at the repeater site, for self-introductions: the National Weather Service (api.weather.gov; US only,
free, no key). One short sentence, e.g. "Weather on Blackstrap Hill tonight: areas of fog then light rain, low near 46,
light west wind." Fetched at most every 30 minutes; any failure just leaves the sentence out."""
from __future__ import annotations

import json
import re
import time
import urllib.request

API = "https://api.weather.gov"
UA = "IrisRF (github.com/killcity/irisrf)"   # NWS asks clients to say who they are
CACHE_S = 1800
DIRS = {"N": "north", "S": "south", "E": "east", "W": "west"}


def _get(url: str, timeout: float) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/geo+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def parse_coords(text: str) -> tuple[float, float] | None:
    """ "43.745, -70.322" -> (43.745, -70.322); None if it isn't a latitude,longitude pair."""
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", text or "")
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def _direction(d: str) -> str:
    return "".join(DIRS.get(c, "") for c in (d or "").upper())


def sentence(period: dict, place: str, units: str = "fahrenheit") -> str:
    """One NWS forecast period as one spoken sentence."""
    name = str(period.get("name") or "").strip()
    sky = str(period.get("shortForecast") or "").strip().lower()
    temp = period.get("temperature")
    if isinstance(temp, (int, float)):
        if (period.get("temperatureUnit") or "F") == "F" and units == "celsius":
            temp = round((temp - 32) * 5 / 9)
        temp = f"{'high' if period.get('isDaytime') else 'low'} near {round(temp)}"
    wind = str(period.get("windSpeed") or "").strip()
    nums = [int(n) for n in re.findall(r"\d+", wind)]
    way = _direction(str(period.get("windDirection") or ""))
    if not nums or max(nums) <= 5:
        wind = f"light {way} wind".replace("  ", " ") if nums else ""
    else:
        speed = (f"{nums[0]} to {nums[1]}" if len(nums) > 1 else str(nums[0])) + " miles per hour"
        wind = f"{way} wind {speed}".strip()
    parts = [p for p in (sky, temp if isinstance(temp, str) else "", wind) if p]
    if not parts:
        return ""
    head = f"Weather on {place}" if place else "Weather at the repeater"
    return f"{head} {name.lower()}: " + ", ".join(parts) + "." if name else f"{head}: " + ", ".join(parts) + "."


class SiteWeather:
    """The current forecast period for one place, cached."""

    def __init__(self, coords: tuple[float, float], place: str = "", units: str = "fahrenheit", log=None,
                 api: str = API, timeout: float = 8.0):
        self.coords, self.place, self.units, self.api, self.timeout = coords, place, units, api, timeout
        self.log = log or (lambda *a: None)
        self._forecast_url: str | None = None
        self._cache: tuple[float, str] = (0.0, "")
        self._retry_at = 0.0       # after a failure, wait before asking again (the web page asks often)

    def line(self, now: float | None = None) -> str:
        now = time.time() if now is None else now
        if (self._cache[1] and now - self._cache[0] < CACHE_S) or now < self._retry_at:
            return self._cache[1] if now - self._cache[0] < 3 * CACHE_S else ""
        try:
            if not self._forecast_url:
                lat, lon = self.coords
                self._forecast_url = _get(f"{self.api}/points/{lat:.4f},{lon:.4f}", self.timeout)["properties"]["forecast"]
            periods = _get(self._forecast_url, self.timeout)["properties"]["periods"]
            text = sentence(periods[0], self.place, self.units) if periods else ""
        except Exception as e:
            self.log("site weather unavailable:", repr(e)[:120])
            self._retry_at = now + 300
            return self._cache[1] if now - self._cache[0] < 3 * CACHE_S else ""   # an older one is still fine
        self._cache = (now, text)
        return text

    # ------------------------------------------------------------ the talking clock: right now, and any alerts
    def current(self, now: float | None = None) -> dict | None:
        """The latest observation at the nearest NWS station: {"temp": int, "sky": str, "wind": str} (any may be
        missing), cached 10 minutes; None when unavailable."""
        now = time.time() if now is None else now
        c = getattr(self, "_obs", (0.0, None))
        if c[1] is not None and now - c[0] < 600:
            return c[1]
        if now < getattr(self, "_obs_retry", 0.0):
            return c[1] if now - c[0] < 3600 else None
        try:
            if not getattr(self, "_station", None):
                lat, lon = self.coords
                pts = _get(f"{self.api}/points/{lat:.4f},{lon:.4f}", self.timeout)["properties"]
                self._forecast_url = self._forecast_url or pts.get("forecast")
                st = _get(pts["observationStations"], self.timeout)["features"]
                self._station = st[0]["properties"]["stationIdentifier"]
            p = _get(f"{self.api}/stations/{self._station}/observations/latest", self.timeout)["properties"]
            out = observation(p, self.units)
        except Exception as e:
            self.log("current weather unavailable:", repr(e)[:120])
            self._obs_retry = now + 300
            return c[1] if now - c[0] < 3600 else None
        self._obs = (now, out)
        return out

    def alerts(self, now: float | None = None) -> list[str]:
        """Active NWS warnings, watches and advisories for the site ("Winter Storm Warning"), cached 10 minutes."""
        now = time.time() if now is None else now
        c = getattr(self, "_alerts", (0.0, []))
        if now - c[0] < 600:
            return c[1]
        try:
            lat, lon = self.coords
            feats = _get(f"{self.api}/alerts/active?point={lat:.4f},{lon:.4f}", self.timeout).get("features", [])
            ev = [str(f["properties"].get("event") or "") for f in feats]
            out = list(dict.fromkeys(e for e in ev if re.search(r"(Warning|Watch|Advisory)$", e)))[:2]
        except Exception as e:
            self.log("weather alerts unavailable:", repr(e)[:120])
            out = c[1]
        self._alerts = (now, out)
        return out


def observation(p: dict, units: str = "fahrenheit") -> dict:
    """An NWS observation (metric values) as spoken parts."""
    out: dict = {}
    t = (p.get("temperature") or {}).get("value")
    if isinstance(t, (int, float)):
        out["temp"] = round(t if units == "celsius" else t * 9 / 5 + 32)
    sky = str(p.get("textDescription") or "").strip().lower()
    if sky:
        out["sky"] = sky
    ws, wd = (p.get("windSpeed") or {}).get("value"), (p.get("windDirection") or {}).get("value")
    if isinstance(ws, (int, float)):
        mph = round(ws / 1.609)
        if mph < 3:
            out["wind"] = "calm"
        else:
            way = ""
            if isinstance(wd, (int, float)):
                way = ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"][
                    round(wd / 45) % 8] + " "
            out["wind"] = f"{way}wind {mph} miles per hour"
    return out
