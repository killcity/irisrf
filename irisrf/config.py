"""Configuration: one TOML file (see config.example.toml) for everything that is specific to a station.

Secrets are never in the file itself: each one is read from an environment variable or from a file that the
config names (``key_env`` / ``key_file``, ``secret_env`` / ``secret_file``, ``password_env`` / ``password_file``).
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any


@dataclass
class Station:
    callsign: str = "N0CALL"
    location: str = ""                 # e.g. "Anytown, ST": the default place for weather and local questions
    units: str = "fahrenheit"          # or "celsius"
    id_style: str = "voice"            # "voice" (the callsign in the assistant's voice) or "cw" (Morse)
    id_text: str = ""                  # what the voice ID says; default: the callsign spelled out ("N 0 C A L L.")
    cw_wpm: float = 22.0
    cw_tone_hz: float = 750.0


@dataclass
class Node:
    number: str = "1999"
    archive_dir: str = "/irisrf/rx/1999"   # app_rpt archivedir/<node>: one WAV per reception + a daily .txt log
    play_dir: str = "/irisrf/play"         # where IrisRF writes the clips it plays
    node_play_dir: str = ""                # the same directory as Asterisk sees it (default: play_dir)
    telemwait_s: float = 0.4               # rpt.conf [wait-times] telemwait, in seconds
    merge_gap_s: float = 0.8               # receptions this close together are one transmission
    keep_recordings_s: float = 900.0       # recordings older than this are deleted


@dataclass
class Ami:
    host: str = "127.0.0.1"
    port: int = 5038
    user: str = "irisrf"
    secret_env: str = "IRISRF_AMI_SECRET"
    secret_file: str = ""


@dataclass
class Web:
    enabled: bool = True
    bind: str = "0.0.0.0"
    port: int = 8090
    user: str = "admin"
    password_env: str = "IRISRF_WEB_PASSWORD"
    password_file: str = ""


@dataclass
class Wake:
    model: str = ""                    # your openWakeWord .onnx model; empty: no on-device wake word (transcript only)
    threshold: float = 0.5
    phrase: str = "Hey Iris"           # shown on the web page and used in the instructions
    window_s: float = 12.0             # first and last window_s of a long transmission are checked
    ncpu: int = 2
    melspec_model: str = ""            # default: fetched once into <data_dir>/models (checksum-pinned)
    embedding_model: str = ""


@dataclass
class Assistant:
    name: str = "Iris"
    # How speech-to-text may spell the name. Nothing is transmitted unless one of these is in the transcript.
    aliases: list[str] = field(default_factory=lambda: ["iris", "irus", "irys", "iras", "irish"])
    instructions_file: str = ""        # replace the built-in instructions entirely (see irisrf/prompt.py)
    extra_instructions: str = ""       # appended to the built-in instructions
    web_search: bool = True            # where the backend supports it


@dataclass
class Limits:
    max_reply_s: float = 45.0
    rate_max: int = 15                 # answers per rate_window_s
    rate_window_s: float = 600.0
    rate_gap_s: float = 15.0           # least seconds between two answers
    context_s: float = 300.0           # questions this close together share their context
    follow_s: float = 0.0              # conversation mode: seconds after an answer when no wake word is needed
    tx_gain: float = 1.6
    slow_s: float = 2.5                # an answer not ready this long after the question gets "Checking on that."
    hold_max_s: float = 20.0
    old_s: float = 60.0                # recordings that ended longer ago than this are skipped (backlog)


@dataclass
class Ack:
    enabled: bool = True
    sound: str = "chirp"


@dataclass
class Tracker:
    enabled: bool = True
    # speech-to-text for callsign statistics and the transcript rescue: "backend" uses the pipeline's STT (or xAI's
    # / OpenAI's when a realtime backend is used), or name one: "xai", "openai", "faster_whisper", "none"
    stt: str = "backend"
    workers: int = 3
    min_s: float = 1.5


@dataclass
class Config:
    station: Station = field(default_factory=Station)
    node: Node = field(default_factory=Node)
    ami: Ami = field(default_factory=Ami)
    web: Web = field(default_factory=Web)
    wake: Wake = field(default_factory=Wake)
    assistant: Assistant = field(default_factory=Assistant)
    limits: Limits = field(default_factory=Limits)
    ack: Ack = field(default_factory=Ack)
    tracker: Tracker = field(default_factory=Tracker)
    data_dir: str = "/data"
    debug: bool = False
    backend: dict[str, Any] = field(default_factory=lambda: {"type": "xai_realtime"})

    @property
    def node_play_dir(self) -> str:
        return self.node.node_play_dir or self.node.play_dir

    def data(self, name: str) -> str:
        return os.path.join(self.data_dir, name)




def _fill(cls, d: dict[str, Any], where: str):
    obj = cls()
    known = {f.name for f in fields(cls)}
    for k, v in d.items():
        if k not in known:
            raise ValueError(f"unknown setting [{where}] {k}")
        setattr(obj, k, v)
    return obj


def load(path: str | os.PathLike | None) -> Config:
    """Read a config file; missing settings keep their defaults. ``None``: all defaults."""
    raw: dict[str, Any] = {}
    if path is not None:
        with open(path, "rb") as f:
            raw = tomllib.load(f)
    cfg = Config()
    classes = {"station": Station, "node": Node, "ami": Ami, "web": Web, "wake": Wake, "assistant": Assistant,
               "limits": Limits, "ack": Ack, "tracker": Tracker}
    for k, v in raw.items():
        if k in classes:
            setattr(cfg, k, _fill(classes[k], v, k))
        elif k == "backend":
            cfg.backend = dict(v)
        elif k in ("data_dir", "debug"):
            setattr(cfg, k, v)
        else:
            raise ValueError(f"unknown section or setting: {k}")
    cfg.backend.setdefault("type", "xai_realtime")
    if os.environ.get("IRISRF_DEBUG") == "1":
        cfg.debug = True
    return cfg


def secret(section: Any, name: str, required: bool = True) -> str:
    """A secret named by ``<name>_env`` (an environment variable) or ``<name>_file`` (a file) in a config section
    (a dataclass or a dict). The environment variable wins."""
    get = section.get if isinstance(section, dict) else lambda k, d=None: getattr(section, k, d)
    env, file = get(f"{name}_env"), get(f"{name}_file")
    if env and os.environ.get(env):
        return os.environ[env].strip()
    if file:
        p = Path(os.path.expanduser(file))
        if p.exists():
            return p.read_text().strip()
    if required:
        raise RuntimeError(f"secret '{name}' not found: set ${env} or create {file or '(no file configured)'}")
    return ""
