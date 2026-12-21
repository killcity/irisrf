"""Plugins: extra abilities for the assistant, switched on per station in the config.

A plugin is a class with a ``name`` that gives the assistant function tools (functions.Tool) and a line or two for
its instructions. Built-in plugins live in this package; others are separate Python packages that register a class
under the ``irisrf.plugins`` entry-point group::

    # pyproject.toml of a third-party plugin
    [project.entry-points."irisrf.plugins"]
    weather_radio = "my_package.plugin:WeatherRadio"

Nothing runs unless the station turns it on::

    [plugins.allstar]
    enabled = true
    # ...the plugin's own options

A plugin that fails to load is logged and skipped: it never stops the assistant.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import Any

from ..functions import Tool

BUILT_IN = {"allstar": "irisrf.plugins.allstar:AllStarPlugin", "kraken": "irisrf.plugins.kraken:KrakenPlugin"}


class Plugin:
    """Base class. ``engine`` is the running Engine (its ``cfg``, ``ami``, ``log``); ``options`` the plugin's
    ``[plugins.<name>]`` section without ``enabled``."""

    name = ""
    description = ""

    def __init__(self, engine: Any, options: dict[str, Any]):
        self.engine, self.options = engine, options

    def tools(self) -> list[Tool]:
        return []

    def instructions(self) -> str:
        """Lines for the assistant's instructions, each starting with "- "."""
        return ""

    def info(self) -> dict:
        """What the web page shows about it."""
        return {"name": self.name, "description": self.description, "tools": [t.name for t in self.tools()]}


def _resolve(spec: str) -> type:
    mod, _, attr = spec.partition(":")
    return getattr(importlib.import_module(mod), attr)


def available() -> dict[str, str]:
    """name -> "module:Class" for the built-in plugins and every installed one."""
    found = dict(BUILT_IN)
    try:
        from importlib.metadata import entry_points
        for ep in entry_points(group="irisrf.plugins"):
            found.setdefault(ep.name, ep.value)
    except Exception:
        pass
    return found


def load(engine: Any, sections: dict[str, dict], log: Callable[..., None]) -> list[Plugin]:
    out: list[Plugin] = []
    known = available()
    for name, section in (sections or {}).items():
        options = dict(section or {})
        if not options.pop("enabled", False):
            continue
        if name not in known:
            log(f"plugin {name}: not installed, skipped")
            continue
        try:
            cls = _resolve(known[name])
            p = cls(engine, options)
            names = [t.name for t in p.tools()]
            out.append(p)
            log(f"plugin {name} loaded ({', '.join(names) or 'no tools'})")
        except Exception as e:
            log(f"plugin {name} failed to load, skipped:", repr(e)[:160])
    return out
