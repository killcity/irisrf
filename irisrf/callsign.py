"""The lookup_callsign function tool: a US amateur callsign's public FCC license record via callook.info.

The record is cut down IN CODE to what may be said on the air: name, person or club, license class, town and state,
expiry (and a club's trustee callsign). The street address, ZIP code, coordinates, grid square and FRN are dropped
before the model ever sees them.
"""

from __future__ import annotations

import json
import re
import urllib.request

US_CALL = re.compile(r"(?:[KNW][A-Z]?|A[A-L])\d[A-Z]{1,3}")

TOOL_NAME = "lookup_callsign"
TOOL_DESCRIPTION = ("Look up a US amateur radio callsign in the FCC license data: name, license class, town and state, "
                    "expiry. Only when the person asks about a callsign; never for the caller's own ID.")
TOOL_PARAMETERS = {"type": "object", "properties": {"callsign": {"type": "string", "description": "e.g. W1AW"}},
                   "required": ["callsign"]}

# realtime APIs (OpenAI Realtime style)
REALTIME_TOOL = {"type": "function", "name": TOOL_NAME, "description": TOOL_DESCRIPTION, "parameters": TOOL_PARAMETERS}
# chat completions (OpenAI-compatible)
CHAT_TOOL = {"type": "function", "function": {"name": TOOL_NAME, "description": TOOL_DESCRIPTION,
                                              "parameters": TOOL_PARAMETERS}}
# Anthropic Messages API
ANTHROPIC_TOOL = {"name": TOOL_NAME, "description": TOOL_DESCRIPTION, "input_schema": TOOL_PARAMETERS}

CALLOOK_URL = "https://callook.info/{call}/json"
_CLASSES = {"E": "Amateur Extra", "EXTRA": "Amateur Extra", "A": "Advanced", "ADVANCED": "Advanced",
            "G": "General", "GENERAL": "General", "T": "Technician", "TECHNICIAN": "Technician",
            "N": "Novice", "NOVICE": "Novice"}


def _nice_name(n: str | None) -> str:
    """"DOE, JANE Q" -> "Jane Q Doe" """
    last, _, first = (n or "").partition(",")
    return " ".join(w.capitalize() for w in (first.strip() + " " + last.strip()).split())


def trim_record(call: str, d: dict) -> dict:
    """callook.info JSON -> only the fields that may go on the air."""
    if d.get("status") != "VALID":
        return {"callsign": call, "found": False}
    club = d.get("type") == "CLUB"
    oc = ((d.get("current") or {}).get("operClass") or "").upper()
    town = (d.get("address") or {}).get("line2", "")
    m = re.match(r"\s*(.*?),\s*([A-Z]{2})\b", town)
    out = {"callsign": call, "found": True, "type": "club" if club else "person",
           "name": (d.get("name") or "").title() if club else _nice_name(d.get("name")),
           "license_class": _CLASSES.get(oc, oc.title()),
           "town": m.group(1).title() if m else "", "state": m.group(2) if m else "",
           "expires": (d.get("otherInfo") or {}).get("expiryDate", "")}
    if club and (d.get("trustee") or {}).get("callsign"):
        out["trustee"] = d["trustee"]["callsign"]
    return out


def lookup_callsign(call: str, url: str = CALLOOK_URL, timeout: float = 8.0) -> dict:
    call = re.sub(r"[^A-Z0-9]", "", str(call).upper())[:7]
    if not US_CALL.fullmatch(call):
        return {"error": "not a US amateur callsign"}
    req = urllib.request.Request(url.format(call=call), headers={"User-Agent": "irisrf"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.loads(r.read())
    return trim_record(call, d)


# words that make a transmission a question about a callsign ("who is W1AW?", "lookups on QRZ for K1ABC", ...)
ASKS_ABOUT_A_CALL = re.compile(r"\b(call ?signs?|look(?:s|ing|ed)? ?ups?|licen[cs]e[ds]?|registered|whose|qrz|views?|"
                               r"page|profile|who(?:'s| is| was| has| owns| holds)|what class|name (?:of|for|on))\b", re.I)
NOT_ASKED = {"skipped": "Not looked up: the caller only gave it as their own station ID. Don't mention this note "
                        "or the callsign; just answer what they asked."}
_WAKE = re.compile(r"\biris\b", re.I)


def _said_after_wake(call: str, heard: str) -> bool:
    """The callsign comes after the assistant's name: it's what they're asking about, not their ID before calling.
    Spelled-out calls ("K C 1 R U J") count too."""
    parts = _WAKE.split(heard)
    if len(parts) < 2:
        return False
    after = re.sub(r"[^A-Z0-9]", "", parts[-1].upper())
    c = re.sub(r"[^A-Z0-9]", "", str(call).upper())
    return len(c) >= 3 and c in after


def run_tool(arguments: str | dict, url: str = CALLOOK_URL, heard: str | None = None) -> dict:
    """Run the tool from a model's call (JSON string or dict); errors come back as a result, never raised.

    ``heard``, what the person said when known: models like to look up the caller's own callsign (said as an ID)
    and then report it as "not found" when it was misheard. Unless they asked about a callsign, nothing is looked up."""
    try:
        args = json.loads(arguments or "{}") if isinstance(arguments, str) else dict(arguments or {})
    except Exception as e:
        return {"error": f"lookup failed: {e}"[:120]}
    call = str(args.get("callsign", ""))
    if heard is not None and not ASKS_ABOUT_A_CALL.search(heard) and not _said_after_wake(call, heard):
        return dict(NOT_ASKED)
    try:
        res = lookup_callsign(call, url=url)
    except Exception as e:  # network, bad JSON: the model says it couldn't look it up
        return {"error": f"lookup failed: {e}"[:120]}
    if res.get("found") is False:
        res["note"] = ("Not in the license data: probably misheard. Only mention that if they asked about this "
                       "callsign; never because they gave it as their ID.")
    return res
