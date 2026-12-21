"""Jammer watch (``jam_watch`` on the web page): dead-carrier key-ups that cut other people off.

Each received transmission is checked for two signs, from the node's recording:
* a DEAD KEY: a short key-up (``DEAD_MAX_S``) with next to no speech in it (``DEAD_VOICED_S``): carrier only, the
  repeater's courtesy tone after it;
* CUT-INS: the repeater's courtesy tone (a steady beep, often doubled) in the MIDDLE of a recording, not only at its
  end: somebody keyed up and dropped while another station was talking, so the repeater beeped over them;
* CUT OFF: a talker silenced. Either their speech stops and dead carrier (full quieting) runs to the end of the
  transmission (a stronger carrier captured the repeater), or their transmission ends mid-word with no courtesy tone
  and a flagged key-up follows within ``CUTOFF_NEXT_S`` (logged under the talker's transmission);
* REPEATS: a flagged key-up whose sound matches an earlier one (the same beep train played again) is marked
  ``repeat_of`` the first, so a recording played over and over shows as one pattern.
Not flagged: the repeater's own tail (a short recording starting within ``TAIL_GAP_S`` of the previous one, or of
this node's own transmission, holding only the courtesy tone). Operators can also mark "someone just got cut off" on
the web page: the last few minutes of recordings are kept as a marked example (``mark``).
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
TAIL_GAP_S = 1.2          # a recording starting this soon after the previous one (or our own transmission)...
TAIL_MAX_S = 2.2          # ...this short, with only a courtesy tone early in it, is the repeater's tail
DEAD_AIR_RMS = 120        # full quieting: a carrier with no audio on it
CUTOFF_AIR_S = 2.0        # dead carrier this long after speech, to the end, is a cut-off
CUTOFF_NEXT_S = 5.0       # a flagged key-up this soon after a transmission that ended mid-word
REPEAT_CORR = 0.85        # loudness-envelope correlation for "the same sound again"
MARK_S = 180              # "someone just got cut off": the recordings of the last three minutes are kept
KEEP_CLIPS = 500          # audio evidence kept (the log itself is kept for good)


def analyse(x: np.ndarray, sr: int) -> dict:
    """{"secs", "voiced_s", "tones": [start seconds of each courtesy tone], "tone_hz"} for one recording."""
    x = np.asarray(x, dtype=float)
    n = max(1, int(sr * FRAME_S))
    win = np.hanning(n)
    fr = np.fft.rfftfreq(n, 1 / sr)
    voiced, beeps, cur = 0, [], None
    rmss: list[float] = []
    tonals: list[bool] = []
    for i in range(0, len(x) - n, n):
        seg = x[i:i + n]
        rms = float(np.sqrt(np.mean(seg ** 2)))
        rmss.append(rms)
        s = np.abs(np.fft.rfft(seg * win))
        k = int(np.argmax(s))
        f = float(fr[k])
        tonal = s[max(0, k - 1):k + 2].sum() / max(float(s.sum()), 1.0) > TONE_RATIO and rms > 200 and 300 < f < 3000
        tonals.append(bool(tonal))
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
    # the end: where speech stopped, and whether dead carrier (or only a courtesy tone) follows it
    vi = [i for i, (r, t) in enumerate(zip(rmss, tonals, strict=True)) if r > VOICE_RMS and not t]
    last_speech = (vi[-1] + 1) * FRAME_S if vi else 0.0
    after = [r for r, t in zip(rmss[len(vi) and vi[-1] + 1:], tonals[len(vi) and vi[-1] + 1:], strict=True) if not t]
    dead_air = sum(1 for r in after if r < DEAD_AIR_RMS) * FRAME_S if vi else 0.0
    return {"secs": round(len(x) / sr, 1), "voiced_s": round(voiced * FRAME_S, 1), "tones": tones,
            "tone_hz": round(float(np.median(hz))) if hz else None,
            "last_speech": round(last_speech, 2), "dead_air": round(dead_air, 2),
            "env": envelope(x, sr)}


def envelope(x: np.ndarray, sr: int, step_s: float = 0.025) -> list[float]:
    """Log loudness every 25 ms: the fingerprint for "the same sound again"."""
    n = max(1, int(sr * step_s))
    m = len(x) // n
    if m == 0:
        return []
    e = np.log1p(np.sqrt((np.asarray(x[:m * n], dtype=float).reshape(m, n) ** 2).mean(1)))
    return [round(float(v), 2) for v in e[:2400]]


def similar(a: list[float], b: list[float]) -> float:
    """Best correlation of two envelopes within +-0.5 s of shift (0 when their lengths differ by over 15 %)."""
    if not a or not b or abs(len(a) - len(b)) > 0.15 * max(len(a), len(b)):
        return 0.0
    A, B = np.asarray(a), np.asarray(b)
    n = min(len(A), len(B))
    best = 0.0
    for s in range(-20, 21):
        p, q = A[max(0, s):n + min(0, s)], B[max(0, -s):n - max(0, s)]
        if len(p) > 20 and p.std() > 0 and q.std() > 0:
            best = max(best, float(np.corrcoef(p, q)[0, 1]))
    return best


def is_tail(a: dict, gap: float | None) -> bool:
    """The repeater's own tail after a transmission: short, right after the previous one, a courtesy tone early on."""
    return (gap is not None and 0 <= gap <= TAIL_GAP_S and a["secs"] <= TAIL_MAX_S and a["voiced_s"] <= 0.3
            and all(t <= 1.2 for t in a["tones"]))


def ended_mid_word(a: dict) -> bool:
    """Speech right up to the end and no courtesy tone after it."""
    return a["voiced_s"] >= 2.0 and a["secs"] - a.get("last_speech", 0) <= 0.2 and \
        not any(t >= a["secs"] - TAIL_S for t in a["tones"])


def classify(a: dict, gap: float | None = None) -> tuple[str | None, int]:
    """(kind or None, cut-ins): "dead key", "cut-ins", "cut off", joined with " + " when several."""
    if is_tail(a, gap):
        return None, 0
    cut = sum(1 for t in a["tones"] if t < a["secs"] - TAIL_S)
    dead = a["secs"] <= DEAD_MAX_S and a["voiced_s"] <= DEAD_VOICED_S
    off = a["voiced_s"] >= 2.0 and a.get("dead_air", 0) >= CUTOFF_AIR_S
    kinds = (["dead key"] if dead else []) + (["cut-ins"] if cut >= 2 else []) + (["cut off"] if off else [])
    return (" + ".join(kinds) or None), cut


def _off(r: dict) -> int:
    """A talker cut off: detected, or marked by an operator."""
    return int("cut off" in r["kind"] or r["kind"] == "marked by an operator")


class JamWatch:
    def __init__(self, data_dir: str, log=None):
        self.path = os.path.join(data_dir, "jam.jsonl")
        self.clips = os.path.join(data_dir, "jam")
        self.log = log or (lambda *a: None)
        self._lock = threading.Lock()
        self.sigs_path = os.path.join(data_dir, "jam-sigs.jsonl")
        self._prev: dict | None = None        # the last real transmission checked (not a tail): {key, t, end, a, paths}
        self._last_end = 0.0                  # when the last recording of any kind ended
        self._last_tx_end = 0.0               # when this node's own transmission ended (note_tx)
        self._tx_keys: list[float] = []       # when this node started transmitting, lately

    def note_tx_end(self, t: float) -> None:
        """This node stopped transmitting (its own answers and announcements): the repeater's tail follows."""
        self._last_tx_end = max(self._last_tx_end, t)

    def note_tx(self, events: list[tuple[str, float]]) -> None:
        """This node's TXKEY / TXUNKEY events (archive.tx_events): its own transmissions are never flagged."""
        for ev, u in events:
            if ev == "TXKEY":
                self._tx_keys = (self._tx_keys + [u])[-50:]
            elif ev == "TXUNKEY":
                self.note_tx_end(u)

    def check(self, key: str, t: float, x: np.ndarray, sr: int, paths: list[str] | None = None,
              df=None) -> dict | None:
        """``df(t0, t1)``: direction finding over the key-up (kraken.Kraken.take), added to the record if it heard it."""
        a = analyse(x, sr)
        if any(abs(t - k) <= 0.3 for k in self._tx_keys):
            return None                       # this node's own transmission (its ID, an answer, an announcement)
        ends = [e for e in (self._last_end, self._last_tx_end) if e]
        gap = min((t - e for e in ends if t - e >= -0.2), default=None)
        self._last_end = max(self._last_end, t + a["secs"])
        if is_tail(a, gap):
            return None                       # the repeater's own tail: not a transmission of its own
        kind, cut = classify(a, gap)
        prev, self._prev = self._prev, {"key": key, "t": t, "end": t + a["secs"], "a": a, "paths": list(paths or [])}
        if kind is None:
            return None
        if prev and ended_mid_word(prev["a"]) and 0 <= t - prev["end"] <= CUTOFF_NEXT_S and "cut off" not in kind \
                and not prev.get("logged"):
            # the talker before this key-up was silenced mid-word: log their transmission too
            pa = prev["a"]
            self._write(prev["key"], prev["t"], pa, "cut off", 0, prev["paths"], None, after=key)
            prev["logged"] = True
        return self._write(key, t, a, kind, cut, list(paths or []), (x, sr), df=df)

    def _write(self, key: str, t: float, a: dict, kind: str, cut: int, paths: list[str], audio, df=None,
               after: str | None = None) -> dict:
        rec = {"id": key, "t": round(t, 1), "kind": kind, "secs": a["secs"], "voiced_s": a["voiced_s"],
               "cut_ins": cut, "tones": len(a["tones"]), "tone_hz": a["tone_hz"]}
        if after:
            rec["followed_by"] = after
        if df is not None:
            try:
                got = df(t, t + a["secs"])
                if got:
                    rec.update(got)
            except Exception as e:
                self.log("jammer watch: direction finding failed:", repr(e)[:100])
        rep = self._repeat(key, a.get("env") or [], t)
        if rep:
            rec["repeat_of"] = rep
        try:
            os.makedirs(self.clips, exist_ok=True)
            dst = os.path.join(self.clips, f"jam-{key}.wav")
            if len(paths) == 1 and os.path.exists(paths[0]):
                shutil.copyfile(paths[0], dst)
                rec["audio"] = os.path.basename(dst)
            elif paths and audio is not None:
                from .audio import write_wav
                write_wav(dst, np.asarray(audio[0], np.int16), audio[1])
                rec["audio"] = os.path.basename(dst)
            elif paths:
                from .audio import read_wav, write_wav
                parts = [read_wav(p) for p in paths if os.path.exists(p)]
                if parts:
                    write_wav(dst, np.concatenate([p[0] for p in parts]).astype(np.int16), parts[0][1])
                    rec["audio"] = os.path.basename(dst)
            for old in sorted(f for f in os.listdir(self.clips) if f.startswith("jam-"))[:-KEEP_CLIPS]:
                os.remove(os.path.join(self.clips, old))
        except Exception as e:
            self.log("jammer watch: couldn't keep the clip:", repr(e)[:100])
        with self._lock, open(self.path, "a") as f:
            f.write(json.dumps(rec) + "\n")
        self.log(f"jammer watch: {kind} ({a['secs']}s, {a['voiced_s']}s of speech, {cut} cut-ins)"
                 f"{' repeat of ' + rep if rep else ''} {key}")
        return rec

    def _repeat(self, key: str, env: list[float], t: float) -> str | None:
        """The first earlier flagged key-up (last 7 days) that sounds the same, if any; and remember this one."""
        if len(env) < 40:
            return None
        found = None
        try:
            with open(self.sigs_path) as f:
                for line in f:
                    s = json.loads(line)
                    if s["t"] >= t - 7 * 86400 and similar(env, s["env"]) >= REPEAT_CORR:
                        found = s.get("first") or s["id"]
                        break
        except FileNotFoundError:
            pass
        except Exception as e:
            self.log("jammer watch: signature check failed:", repr(e)[:100])
        try:
            with self._lock, open(self.sigs_path, "a") as f:
                f.write(json.dumps({"id": key, "t": round(t, 1), "first": found, "env": env[:400]}) + "\n")
        except Exception:
            pass
        return found

    def mark(self, archive_dir: str, who: str = "", now: float | None = None) -> dict:
        """An operator heard someone get cut off: keep the recordings of the last ``MARK_S`` as a marked example."""
        import glob
        now = time.time() if now is None else now
        name = "marked-" + time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
        dst = os.path.join(self.clips, name)
        os.makedirs(dst, exist_ok=True)
        os.chmod(dst, 0o700)
        n = 0
        for p in sorted(glob.glob(os.path.join(archive_dir, "*.wav"))):
            if os.path.getmtime(p) >= now - MARK_S:
                shutil.copy2(p, dst)
                n += 1
        rec = {"id": name, "t": round(now, 1), "kind": "marked by an operator", "secs": 0, "voiced_s": 0,
               "cut_ins": 0, "tones": 0, "tone_hz": None, "files": n, "by": who[:40]}
        with self._lock, open(self.path, "a") as f:
            f.write(json.dumps(rec) + "\n")
        self.log(f"jammer watch: marked by {who or 'an operator'}: {n} recordings kept in jam/{name}")
        return {"ok": True, "files": n}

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
                e = {"start": r["t"], "end": r["t"], "dead": 0, "cut_ins": 0, "off": 0, "repeats": 0, "flags": 0,
                     "clips": []}
                eps.append(e)
            e["end"] = r["t"] + r.get("secs", 0)
            e["flags"] += 1
            e["dead"] += "dead key" in r["kind"]
            e["cut_ins"] += r.get("cut_ins", 0)
            e["off"] += _off(r)
            e["repeats"] += bool(r.get("repeat_of"))
            if r.get("audio") and os.path.exists(os.path.join(self.clips, r["audio"])):
                e["clips"].append({"audio": r["audio"], "time": time.strftime("%H:%M:%S", time.localtime(r["t"])),
                                   "kind": r["kind"]})
        days = []
        for i in range(13, -1, -1):
            a = day0 - i * 86400
            rs = [r for r in recs if a <= r["t"] < a + 86400]
            days.append({"d": time.strftime("%a %d", time.localtime(a)),
                         "dead": sum("dead key" in r["kind"] for r in rs),
                         "cut": sum(r.get("cut_ins", 0) for r in rs), "off": sum(_off(r) for r in rs)})
        today = [r for r in recs if r["t"] >= day0]
        fmt = lambda t: time.strftime("%a %H:%M", time.localtime(t))   # noqa: E731
        return {"today": {"episodes": sum(1 for e in eps if e["end"] >= day0),
                          "dead": sum("dead key" in r["kind"] for r in today),
                          "cut_ins": sum(r.get("cut_ins", 0) for r in today),
                          "off": sum(_off(r) for r in today)},
                "days": days,
                "episodes": [{"start": fmt(e["start"]), "end": time.strftime("%H:%M", time.localtime(e["end"])),
                              "minutes": max(1, round((e["end"] - e["start"]) / 60)), "dead": e["dead"],
                              "cut_ins": e["cut_ins"], "off": e["off"], "repeats": e["repeats"],
                              "clips": e["clips"][-6:]} for e in eps][-15:][::-1]}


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
            d = by.setdefault(day(r["t"]), {"dead": 0, "cut": 0, "off": 0})
            d["dead"] += "dead key" in r["kind"]
            d["cut"] += r.get("cut_ins", 0)
            d["off"] += _off(r)
            hours[time.localtime(r["t"]).tm_hour] += 1
        days = []
        t = time.mktime(time.localtime(recs[0]["t"])[:3] + (12, 0, 0, 0, 0, -1))
        while day(t) <= day(now):
            k = day(t)
            days.append({"d": k, **by.get(k, {"dead": 0, "cut": 0, "off": 0})})
            t += 86400
        dfs = [{"time": time.strftime("%Y-%m-%d %H:%M", time.localtime(r["t"])), "kind": r["kind"], "df": r["df"],
                "fix": r.get("fix")} for r in recs if r.get("df")][-40:]
        return {"days": days, "hours": hours, "first": day(recs[0]["t"]), "df": dfs,
                "total": {"dead": sum(d["dead"] for d in days), "cut_ins": sum(d["cut"] for d in days),
                          "off": sum(d["off"] for d in days), "repeats": sum(bool(r.get("repeat_of")) for r in recs),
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
