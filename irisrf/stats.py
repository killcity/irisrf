"""What the web page shows: today's numbers, recent questions, charts, callsigns. Built from the activity records.

``src`` is the Engine (or the demo's made-up equivalent, demo.py): it has ``recs``, ``settings``, ``events``,
``conv``, ``tracker``, ``hist_dir``, ``cfg`` and ``voices()``.
"""

from __future__ import annotations

import os
import re
import time

from . import sounds

ASKED = ("answered", "refused (question)", "refused (answer)", "rate limit")


def web_state(src, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    recs = list(src.recs)
    day0 = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
    today = [r for r in recs if r.get("t", 0) >= day0]
    asked = [r for r in today if r.get("asked") or r.get("wake")]
    stats = {"q": sum(1 for r in today if r.get("wake") or r.get("rescued")),
             "a": sum(1 for r in today if r.get("transmitted")),
             "f": sum(1 for r in today if r.get("result") == "false trigger"),
             "r": sum(1 for r in today if str(r.get("result", "")).startswith("refused") or r.get("result") == "rate limit")}
    # the last 24 h by hour: transmissions and keyed minutes; questions by outcome
    h0 = int(now // 3600) * 3600 - 23 * 3600
    hours = []
    for i in range(24):
        a, b = h0 + i * 3600, h0 + (i + 1) * 3600
        rs = [r for r in recs if a <= r.get("t", 0) < b]
        hours.append({"h": time.strftime("%H", time.localtime(a)), "tx": len(rs),
                      "min": round(sum(r.get("secs_rx", 0) for r in rs) / 60, 1),
                      "answered": sum(1 for r in rs if r.get("transmitted")),
                      "other": sum(1 for r in rs if (r.get("wake") or r.get("asked")) and not r.get("transmitted"))})
    lat = [{"id": r["id"], "wait": r.get("t_wait", 0), "wake": r.get("t_wake", 0), "ai": r.get("t_ai", 0)}
           for r in recs if r.get("transmitted")][-20:]
    week = [r for r in recs if r.get("t", 0) >= now - 7 * 86400]
    scores = [r.get("wake_score", 0) for r in week if "wake_score" in r]
    edges = [0, 0.01, 0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 0.9, 1.01]
    hist = [{"lo": edges[i], "n": sum(1 for s in scores if edges[i] <= s < edges[i + 1]),
             "said": sum(1 for r in week if edges[i] <= r.get("wake_score", -1) < edges[i + 1]
                         and r.get("result") in ASKED)}
            for i in range(len(edges) - 1)]
    from .engine import TOPICS
    topics: dict[str, int] = {}
    for r in week:
        if r.get("transmitted") and r.get("heard"):
            hit = [n for n, rx in TOPICS if re.search(rx, r["heard"], re.I)]
            for n in (hit[:1] or ["Other"]):
                topics[n] = topics.get(n, 0) + 1
    outcomes: dict[str, int] = {}
    for r in week:
        if r.get("wake") or r.get("asked"):
            outcomes[r["result"]] = outcomes.get(r["result"], 0) + 1
    false = [{"time": time.strftime("%a %H:%M", time.localtime(r["t"])), "heard": r.get("heard", ""),
              "score": r.get("wake_score")} for r in week if r.get("result") == "false trigger"][-10:]
    hist_dir = src.hist_dir

    def audio_of(r):
        a = r.get("audio")
        return a if a and os.path.exists(os.path.join(hist_dir, a)) else None

    qa = [{"id": r["id"], "time": time.strftime("%a %H:%M:%S", time.localtime(r["t"])), "heard": r.get("heard", ""),
           "answer": r.get("answer", ""), "result": r.get("result", ""), "transmitted": r.get("transmitted", False),
           "secs": r.get("secs_tx"), "audio": audio_of(r), "latency": r.get("t_total")}
          for r in asked][-40:][::-1]
    last = recs[-1]["t"] if recs else None
    busiest = max(hours, key=lambda h: h["min"]) if hours else None
    rpt = {"talk_min": round(sum(r.get("secs_rx", 0) for r in today) / 60, 1), "tx": len(today),
           "busiest": f'{busiest["h"]}:00 ({busiest["min"]} min)' if busiest and busiest["min"] else "–"}
    calls = src.tracker.summary(day0) if src.tracker else {"calls": [], "checked": 0, "with_id": 0}
    cfg = src.cfg
    return {"name": cfg.assistant.name, "wake_phrase": cfg.wake.phrase, "callsign": cfg.station.callsign,
            "node": cfg.node.number,
            "sounds": [{"id": a, "name": b, "desc": c} for a, b, c in sounds.SOUNDS], "repeater": rpt,
            "callsigns": calls, "settings": src.settings, "on_air": now < src.conv["played"], "stats": stats,
            "qa": qa, "events": src.events[-80:],
            "last_rx": time.strftime("%H:%M:%S", time.localtime(last)) if last else None, "voices": src.voices(),
            "hours": hours, "latency": lat, "scores": hist, "threshold": src.settings["threshold"], "topics": topics,
            "outcomes": outcomes, "false": false, "week_tx": len(week)}
