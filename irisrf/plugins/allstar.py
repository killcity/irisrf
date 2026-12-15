"""AllStar node status: "Hey Iris, what are we connected to?"

Read only: it runs ``rpt lstats`` / ``rpt nodes`` on the node through the manager interface IrisRF already uses
for playing audio, and nothing else (see ``READ_ONLY``). Connecting and disconnecting are deliberately not here yet.

    [plugins.allstar]
    enabled = true
    names = { "2560" = "the Maine hub" }    # optional: how to say some nodes
"""

from __future__ import annotations

import re
from typing import Any

from ..functions import Tool
from . import Plugin

READ_ONLY = ("rpt lstats ", "rpt nodes ")
MODES = {"T": "transceive", "R": "monitor (listen only)", "C": "connecting", "L": "local monitor"}
ROW = re.compile(r"^\s*(\S+)\s+(\S+)\s+(\d+)\s+(IN|OUT)\s+(\S+)\s+(\S+)\s*$")

DESCRIPTION = ("This station's AllStar node: which other nodes it's linked to right now, in which mode and for how "
               "long. Use it for questions like \"what are we connected to?\" or \"are we linked to anything?\".")


def _output(raw: str) -> list[str]:
    return [line[len("Output:"):].strip() for line in raw.splitlines() if line.startswith("Output:")]


def parse_lstats(raw: str) -> list[dict]:
    links = []
    for line in _output(raw):
        m = ROW.match(line)
        if m and m.group(1) not in ("NODE", "----"):
            links.append({"node": m.group(1), "direction": m.group(4), "connected_for": m.group(5),
                          "state": m.group(6).lower()})
    return links


def parse_nodes(raw: str) -> dict[str, str]:
    """``rpt nodes``: "T2560, R27225, ..." -> {"2560": "transceive", ...} (everything linked, also through others)."""
    out = {}
    for line in _output(raw):
        for tok in re.split(r"[,\s]+", line):
            m = re.fullmatch(r"([TRCL])(\d{3,7})", tok)
            if m:
                out[m.group(2)] = MODES[m.group(1)]
    return out


class AllStarPlugin(Plugin):
    name = "allstar"
    description = "AllStar node status (read only): what the node is linked to."

    def __init__(self, engine: Any, options: dict[str, Any]):
        super().__init__(engine, options)
        self.node = str(options.get("node") or engine.cfg.node.number)
        if not re.fullmatch(r"\d{3,7}", self.node):
            raise ValueError(f"bad node number {self.node!r}")
        self.names = {str(k): str(v)[:40] for k, v in (options.get("names") or {}).items()}
        unknown = set(options) - {"node", "names"}
        if unknown:
            raise ValueError(f"unknown option(s) {', '.join(sorted(unknown))}")

    def _run(self, cmd: str) -> str:
        if not cmd.startswith(READ_ONLY):
            raise PermissionError("the AllStar plugin is read only")
        return self.engine.ami.command(cmd)

    def status(self) -> dict:
        direct = parse_lstats(self._run(f"rpt lstats {self.node}"))
        everything = parse_nodes(self._run(f"rpt nodes {self.node}"))
        for link in direct:
            link["mode"] = everything.get(link["node"], "transceive")
            if link["node"] in self.names:
                link["name"] = self.names[link["node"]]
        through = sorted(set(everything) - {link["node"] for link in direct})
        return {"node": self.node, "linked": bool(direct), "links": direct,
                "also_reachable_through_them": len(through),
                "note": "Say node numbers digit by digit. You can't connect or disconnect nodes: an operator can."}

    def tools(self) -> list[Tool]:
        return [Tool("node_status", DESCRIPTION, {"type": "object", "properties": {}},
                     lambda args: self.status())]

    def instructions(self) -> str:
        return ("- You can check this station's AllStar links with the node_status tool. You can't connect or "
                "disconnect nodes; if asked, say an operator can.")
