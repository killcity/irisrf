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
    phrases = cfg.wake.all_phrases()
    return {"name": cfg.assistant.name, "wake_phrase": phrases[-1], "phrases": phrases,
            "callsign": src.settings.get("station_call") or cfg.station.callsign,
            "on_air_now": src.on_air(now) if hasattr(src, "on_air") else True,
            "off_switch": src.off_switch() if hasattr(src, "off_switch") else False,
            "guarded_now": (src.guarded(now) is not None) if hasattr(src, "guarded") else False,
            "usage": src.usage_info() if hasattr(src, "usage_info") else None,
            "node": cfg.node.number,
            "sounds": [{"id": a, "name": b, "desc": c} for a, b, c in sounds.SOUNDS], "repeater": rpt,
            "callsigns": calls, "settings": src.settings, "on_air": now < src.conv["played"], "stats": stats,
            "qa": qa, "events": src.events[-80:],
            "last_rx": time.strftime("%H:%M:%S", time.localtime(last)) if last else None, "voices": src.voices(),
            "hours": hours, "latency": lat, "scores": hist, "threshold": src.settings["threshold"], "topics": topics,
            "outcomes": outcomes, "false": false, "week_tx": len(week),
            "announce": src.announce_info() if hasattr(src, "announce_info") else None,
            "say_callsigns": bool(getattr(getattr(cfg, "stats", None), "say_callsigns", False)),
            "jam": src.jam.summary(now) if getattr(src, "jam", None) is not None else None,
            "plugins": _plugins(src)}


def _plugins(src) -> list[dict]:
    """Every plugin this install has, loaded or not, for the Settings tab's Plugins card."""
    try:
        from .plugins import _resolve, available
        loaded = {p.name: p for p in getattr(src, "plugins", None) or []}
        out = []
        for name, spec in sorted(available().items()):
            p = loaded.get(name)
            if p:
                out.append({"name": name, "loaded": True, **p.info()})
                continue
            try:
                desc = _resolve(spec).description
            except Exception:
                desc = ""
            out.append({"name": name, "loaded": False, "description": desc})
        return out
    except Exception:
        return []


# ---------------------------------------------------------------- the repeater_stats tool (said on the air)
STATS_PARAMETERS = {"type": "object", "properties": {"period": {"type": "string", "enum": ["today", "week", "month", "all"],
                    "description": "time span; 'week' if they don't say"}}, "required": []}
STATS_CALL_PARAMETERS = {"type": "object", "properties": {
    **STATS_PARAMETERS["properties"],
    "callsign": {"type": "string", "description": "for 'when was W1ABC last on?': that callsign, letters and digits "
                                                  "only (W1ABC); the answer covers the whole history"}}, "required": []}
STATS_DESCRIPTION = ("Activity on this repeater as heard by the node: busiest hours and days, airtime, how many stations, "
                     "and what people have asked you about. Use it for any question about the repeater's own activity.")
STATS_CALL_DESCRIPTION = STATS_DESCRIPTION + (" With callsign: when that station was last heard on this repeater "
                                              "(\"when was W1ABC last on?\", \"have you heard W1ABC today?\").")


def hour_name(h: int) -> str:
    return "midnight" if h == 0 else "noon" if h == 12 else f"{h % 12} {'am' if h < 12 else 'pm'}"


def last_heard(src, call: str, now: float | None = None) -> dict:
    """When one callsign was last heard on the repeater (IDing itself, or failing that, mentioned)."""
    now = time.time() if now is None else now
    call = re.sub(r"[^A-Z0-9]", "", (call or "").upper())
    if src.tracker is None or not call:
        return {"note": "no callsign history kept on this node"}
    r = src.tracker.summary(0, call=call)

    def when(t: float) -> str:
        lt, today = time.localtime(t), time.localtime(now)
        days = (time.mktime(today[:3] + (0, 0, 0, 0, 0, -1)) - time.mktime(lt[:3] + (0, 0, 0, 0, 0, -1))) // 86400
        day = "today" if days <= 0 else "yesterday" if days == 1 else time.strftime("%A %B %d", lt)
        return f"{day} at {time.strftime('%I:%M %p', lt).lstrip('0')}"
    first = min((x["t"] for x in src.tracker.recs), default=now)
    out: dict = {"callsign": call, "history_since": time.strftime("%B %d", time.localtime(first))}
    if r.get("last_on_air"):
        out["last_on_air"] = when(r["last_on_air"])
    elif r.get("last_mentioned"):
        out["not_heard_iding"] = True
        out["last_mentioned_on_air"] = when(r["last_mentioned"])
    else:
        out["not_heard"] = True
    out["how_to_answer"] = ("One sentence: when it was last on. Only that time, nothing about what was said or with "
                            "whom. Not heard: say so, since history_since. Callsigns on the air are heard by ear, so "
                            "a miss doesn't prove they weren't on.")
    return out


def repeater_stats(src, period: str = "week", say_callsigns: bool = False, now: float | None = None) -> dict:
    """What the node has heard, boiled down for a spoken answer. Questions asked of the assistant are the only words
    used here (the net recap is its own tool, recap.py); callsigns only with ``say_callsigns``."""
    now = time.time() if now is None else now
    if period == "today":
        since = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
    else:
        since = now - {"week": 7, "month": 30, "all": 100000}.get(period or "week", 7) * 86400
        period = period if period in ("week", "month", "all") else "week"
    recs = list(src.recs)
    rs = [r for r in recs if r.get("t", 0) >= since and r.get("secs_rx") and r.get("result") != "old"]
    if not rs:
        return {"period": period, "transmissions": 0, "note": "nothing heard in that period"}
    hours: dict[int, float] = {}
    days: dict[str, float] = {}
    for r in rs:
        lt = time.localtime(r["t"])
        hours[lt.tm_hour] = hours.get(lt.tm_hour, 0) + r["secs_rx"]
        d = time.strftime("%A", lt)
        days[d] = days.get(d, 0) + r["secs_rx"]
    first = min(r.get("t", now) for r in recs)
    out: dict = {"period": period, "data_since": time.strftime("%B %d", time.localtime(first)),
                 "transmissions": len(rs), "airtime_minutes": round(sum(r["secs_rx"] for r in rs) / 60, 1),
                 "busiest_hours": [f"{hour_name(h)} ({round(v / 60, 1)} min)"
                                   for h, v in sorted(hours.items(), key=lambda kv: -kv[1])[:3]]}
    if now - max(first, since) >= 2 * 86400:   # a day or so of history says nothing about quiet hours
        out["quiet_hours"] = [hour_name(h) for h in range(24) if h not in hours]
    if len(days) > 1:
        out["busiest_days"] = [f"{d} ({round(v / 60, 1)} min)" for d, v in sorted(days.items(), key=lambda kv: -kv[1])[:3]]
    if src.tracker is not None:
        calls = src.tracker.summary(since)["calls"]
        out["stations_heard"] = len(calls)
        if say_callsigns:
            out["most_heard_callsigns"] = [{"callsign": d["call"], "transmissions": d["tx"], "talk_minutes": d["min"]}
                                           for d in calls if d.get("tx")][:5]
    from .engine import TOPICS
    qs = [r["heard"].strip() for r in rs if r.get("transmitted") and r.get("heard")]
    topics: dict[str, int] = {}
    for q in qs:
        hit = [n for n, rx in TOPICS if re.search(rx, q, re.I)]
        for n in (hit[:1] or ["Other"]):
            topics[n] = topics.get(n, 0) + 1
    out["questions_asked_to_you"] = len(qs)
    out["question_topics"] = dict(sorted(topics.items(), key=lambda kv: -kv[1]))
    out["recent_questions"] = [q[:140] for q in qs[-30:]]
    out["how_to_answer"] = ("Sum up in a sentence or two, don't read lists. Topics: group the questions into a few "
                            "themes; never quote anyone or say who asked what. Mention data_since if the history is short."
                            + (" Callsigns: only their talk time and counts, nothing else about the people."
                               if say_callsigns else " Don't name any callsigns."))
    return out


def stats_tool(src, say_callsigns: bool = False):
    from .functions import Tool
    if not say_callsigns:
        return Tool("repeater_stats", STATS_DESCRIPTION, STATS_PARAMETERS,
                    lambda args: repeater_stats(src, args.get("period") or "week", say_callsigns))

    def run(args: dict) -> dict:
        if args.get("callsign"):
            return last_heard(src, args["callsign"])
        return repeater_stats(src, args.get("period") or "week", say_callsigns)
    return Tool("repeater_stats", STATS_CALL_DESCRIPTION, STATS_CALL_PARAMETERS, run)
