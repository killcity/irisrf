"""Jammer watch (``jam_watch`` on the web page): dead-carrier key-ups that cut other people off.

Each received transmission is checked for two signs, from the node's recording:
* a DEAD KEY: a short key-up (``DEAD_MAX_S``) with next to no speech in it (``DEAD_VOICED_S``): carrier only, the
  repeater's courtesy tone after it;
* CUT-INS: the repeater's courtesy tone (a steady beep, often doubled) in the MIDDLE of a recording, not only at its
  end: somebody keyed up and dropped while another station was talking, so the repeater beeped over them.
Flagged transmissions go to jam.jsonl (time, length, kind, courtesy tones, speech seconds) and their audio to jam/
(the newest ``KEEP_CLIPS``, as evidence); the log is never pruned, so the history goes back to the first day. Flags within ``EPISODE_GAP_S`` of each other make one episode. Nothing is
said on the air about it; the Repeater tab shows it.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time

import numpy as np

FRAME_S = 0.05
DEAD_MAX_S = 8.0
DEAD_VOICED_S = 0.6
VOICE_RMS = 1500
TONE_RATIO = 0.45
TAIL_S = 2.5              # a courtesy tone this close to the end is the normal one
EPISODE_GAP_S = 600
KEEP_CLIPS = 500          # audio evidence kept (the log itself is kept for good)


def analyse(x: np.ndarray, sr: int) -> dict:
    """{"secs", "voiced_s", "tones": [start seconds of each courtesy tone], "tone_hz"} for one recording."""
    x = np.asarray(x, dtype=float)
    n = max(1, int(sr * FRAME_S))
    win = np.hanning(n)
    fr = np.fft.rfftfreq(n, 1 / sr)
    voiced, beeps, cur = 0, [], None
    for i in range(0, len(x) - n, n):
        seg = x[i:i + n]
        rms = float(np.sqrt(np.mean(seg ** 2)))
        s = np.abs(np.fft.rfft(seg * win))
        k = int(np.argmax(s))
        f = float(fr[k])
        tonal = s[max(0, k - 1):k + 2].sum() / max(float(s.sum()), 1.0) > TONE_RATIO and rms > 200 and 300 < f < 3000
        if rms > VOICE_RMS and not tonal:
            voiced += 1
        if tonal and cur is not None and abs(cur[1] - f) <= 25:
            cur[2] += 1
        else:
            if cur is not None and cur[2] >= 2:
                beeps.append((cur[0], cur[1]))
            cur = [i / sr, f, 1] if tonal else None
    if cur is not None and cur[2] >= 2:
        beeps.append((cur[0], cur[1]))
    tones: list[float] = []
    hz: list[float] = []
    for t, f in beeps:                   # a double beep (or a triple) is one courtesy tone
        if tones and t - tones[-1] < 0.6:
            continue
        tones.append(round(t, 2))
        hz.append(f)
    return {"secs": round(len(x) / sr, 1), "voiced_s": round(voiced * FRAME_S, 1), "tones": tones,
            "tone_hz": round(float(np.median(hz))) if hz else None}


def classify(a: dict) -> tuple[str | None, int]:
    """(kind or None, cut-ins): "dead key", "cut-ins", or both as "dead key + cut-ins"."""
    cut = sum(1 for t in a["tones"] if t < a["secs"] - TAIL_S)
    dead = a["secs"] <= DEAD_MAX_S and a["voiced_s"] <= DEAD_VOICED_S
    kinds = (["dead key"] if dead else []) + (["cut-ins"] if cut >= 2 else [])
    return (" + ".join(kinds) or None), cut


class JamWatch:
    def __init__(self, data_dir: str, log=None):
        self.path = os.path.join(data_dir, "jam.jsonl")
        self.clips = os.path.join(data_dir, "jam")
        self.log = log or (lambda *a: None)
        self._lock = threading.Lock()

    def check(self, key: str, t: float, x: np.ndarray, sr: int, paths: list[str] | None = None,
              df=None) -> dict | None:
        """``df(t0, t1)``: direction finding over the key-up (kraken.Kraken.take), added to the record if it heard it."""
        a = analyse(x, sr)
        kind, cut = classify(a)
        if kind is None:
            return None
        rec = {"id": key, "t": round(t, 1), "kind": kind, "secs": a["secs"], "voiced_s": a["voiced_s"],
               "cut_ins": cut, "tones": len(a["tones"]), "tone_hz": a["tone_hz"]}
        if df is not None:
            try:
                got = df(t, t + a["secs"])
                if got:
                    rec.update(got)
            except Exception as e:
                self.log("jammer watch: direction finding failed:", repr(e)[:100])
        try:
            os.makedirs(self.clips, exist_ok=True)
            if paths:
                dst = os.path.join(self.clips, f"jam-{key}.wav")
                if len(paths) == 1:
                    shutil.copyfile(paths[0], dst)
                else:
                    from .audio import write_wav
                    write_wav(dst, np.asarray(x, np.int16), sr)
                rec["audio"] = os.path.basename(dst)
                for old in sorted(os.listdir(self.clips))[:-KEEP_CLIPS]:
                    os.remove(os.path.join(self.clips, old))
        except Exception as e:
            self.log("jammer watch: couldn't keep the clip:", repr(e)[:100])
        with self._lock, open(self.path, "a") as f:
            f.write(json.dumps(rec) + "\n")
        self.log(f"jammer watch: {kind} ({a['secs']}s, {a['voiced_s']}s of speech, {cut} cut-ins) {key}")
        return rec

    def records(self, since: float = 0) -> list[dict]:
        try:
            with open(self.path) as f:
                return [r for r in (json.loads(x) for x in f if x.strip()) if r.get("t", 0) >= since]
        except FileNotFoundError:
            return []

    def summary(self, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        day0 = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
        recs = self.records(day0 - 13 * 86400)
        eps: list[dict] = []
        for r in recs:
            if eps and r["t"] - eps[-1]["end"] <= EPISODE_GAP_S:
                e = eps[-1]
            else:
                e = {"start": r["t"], "end": r["t"], "dead": 0, "cut_ins": 0, "flags": 0, "clips": []}
                eps.append(e)
            e["end"] = r["t"] + r.get("secs", 0)
            e["flags"] += 1
            e["dead"] += "dead key" in r["kind"]
            e["cut_ins"] += r.get("cut_ins", 0)
            if r.get("audio") and os.path.exists(os.path.join(self.clips, r["audio"])):
                e["clips"].append({"audio": r["audio"], "time": time.strftime("%H:%M:%S", time.localtime(r["t"])),
                                   "kind": r["kind"]})
        days = []
        for i in range(13, -1, -1):
            a = day0 - i * 86400
            rs = [r for r in recs if a <= r["t"] < a + 86400]
            days.append({"d": time.strftime("%a %d", time.localtime(a)),
                         "dead": sum("dead key" in r["kind"] for r in rs),
                         "cut": sum(r.get("cut_ins", 0) for r in rs)})
        today = [r for r in recs if r["t"] >= day0]
        fmt = lambda t: time.strftime("%a %H:%M", time.localtime(t))   # noqa: E731
        return {"today": {"episodes": sum(1 for e in eps if e["end"] >= day0),
                          "dead": sum("dead key" in r["kind"] for r in today),
                          "cut_ins": sum(r.get("cut_ins", 0) for r in today)},
                "days": days,
                "episodes": [{"start": fmt(e["start"]), "end": time.strftime("%H:%M", time.localtime(e["end"])),
                              "minutes": max(1, round((e["end"] - e["start"]) / 60)), "dead": e["dead"],
                              "cut_ins": e["cut_ins"], "clips": e["clips"][-6:]} for e in eps][-15:][::-1]}


    def history(self, now: float | None = None) -> dict:
        """The whole log by day (every day from the first record to today, empty days included) and by hour of day,
        for the Stats tab's Jamming chart."""
        now = time.time() if now is None else now
        recs = self.records(0)
        if not recs:
            return {"days": [], "hours": [0] * 24, "first": None, "df": [],
                    "total": {"dead": 0, "cut_ins": 0, "flags": 0}}
        day = lambda t: time.strftime("%Y-%m-%d", time.localtime(t))   # noqa: E731
        by: dict[str, dict] = {}
        hours = [0] * 24
        for r in recs:
            d = by.setdefault(day(r["t"]), {"dead": 0, "cut": 0})
            d["dead"] += "dead key" in r["kind"]
            d["cut"] += r.get("cut_ins", 0)
            hours[time.localtime(r["t"]).tm_hour] += 1
        days = []
        t = time.mktime(time.localtime(recs[0]["t"])[:3] + (12, 0, 0, 0, 0, -1))
        while day(t) <= day(now):
            k = day(t)
            days.append({"d": k, **by.get(k, {"dead": 0, "cut": 0})})
            t += 86400
        dfs = [{"time": time.strftime("%Y-%m-%d %H:%M", time.localtime(r["t"])), "kind": r["kind"], "df": r["df"],
                "fix": r.get("fix")} for r in recs if r.get("df")][-40:]
        return {"days": days, "hours": hours, "first": day(recs[0]["t"]), "df": dfs,
                "total": {"dead": sum(d["dead"] for d in days), "cut_ins": sum(d["cut"] for d in days),
                          "flags": len(recs)}}

    def csv(self) -> str:
        """Every flagged key-up, for a report: local time, kind, seconds, seconds of speech, cut-ins, courtesy tones."""
        rows = ["time,kind,seconds,speech_seconds,cut_ins,courtesy_tones,tone_hz,clip,bearings,fix_lat,fix_lon"]
        for r in self.records(0):
            rows.append(",".join([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["t"])), r["kind"],
                                  str(r.get("secs", "")), str(r.get("voiced_s", "")), str(r.get("cut_ins", "")),
                                  str(r.get("tones", "")), str(r.get("tone_hz") or ""), r.get("audio", ""),
                                  " ".join(f"{d['station'].replace(' ', '_')}:{d['bearing']}"
                                           for d in r.get("df", [])),
                                  str(r.get("fix", {}).get("lat", "")), str(r.get("fix", {}).get("lon", ""))]))
        return "\n".join(rows) + "\n"
