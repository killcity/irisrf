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
TOOL_DESCRIPTION = "Look up a US amateur radio callsign in the FCC license data: name, license class, town and state, expiry."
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


def run_tool(arguments: str | dict, url: str = CALLOOK_URL) -> dict:
    """Run the tool from a model's call (JSON string or dict); errors come back as a result, never raised."""
    try:
        args = json.loads(arguments or "{}") if isinstance(arguments, str) else dict(arguments or {})
        return lookup_callsign(args.get("callsign", ""), url=url)
    except Exception as e:  # network, bad JSON: the model says it couldn't look it up
        return {"error": f"lookup failed: {e}"[:120]}
