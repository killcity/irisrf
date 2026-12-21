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
    site: str = ""                     # the repeater site's name, e.g. "Blackstrap Hill" (for the weather line)
    coords: str = ""                   # its "latitude,longitude": the weather in self-introductions (US only)
    id_style: str = "voice"            # "voice" (the callsign in the assistant's voice) or "cw" (Morse)
    id_text: str = ""                  # what the voice ID says; default: the callsign spelled out ("N 0 C A L L.")
    cw_wpm: float = 22.0
    cw_tone_hz: float = 750.0
    # The licensee / control operator (default: the station callsign) and, optionally, their name. Both go into the
    # assistant's instructions so it can say whose station this is. Callsign, licensee and name can also be changed
    # on the web page (Settings, Station); the page's values are kept in <data_dir>/settings.json and win.
    licensee: str = ""
    operator_name: str = ""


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
    totp_env: str = "IRISRF_WEB_TOTP"      # authenticator (TOTP) secret: sign-in then also asks for the code
    totp_file: str = ""                    # make one with `irisrf totp`
    basic_auth: bool = False               # also accept HTTP Basic auth (scripts; direct connections, no TOTP only)
    public_url: str = ""                   # the page's https address (e.g. a Cloudflare Tunnel's): needed for passkeys
    passkeys: bool = True                  # offer passkey sign-in (when public_url is set; webauthn installed)
    # single sign-on through Cloudflare Access (see web/access.py and SECURITY.md): on with access_sso = true and all
    # three values; off, the tunnel shows IrisRF's own sign-in page
    access_sso: bool = False
    access_team_domain: str = ""           # e.g. "yourteam.cloudflareaccess.com"
    access_aud: str = ""                   # the Access application's AUD tag
    access_users: dict = field(default_factory=dict)   # email -> "admin" | "operator"


@dataclass
class Wake:
    model: str = ""                    # your openWakeWord .onnx model; empty: no on-device wake word (transcript only)
    threshold: float = 0.5
    phrase: str = "Hey Iris"           # shown on the web page and used in the instructions
    # More than one wake word (e.g. during a rename): every model, each with its own threshold (same order as
    # models; missing ones use `threshold`), and every phrase people may say. `model`/`phrase` are the one-model form.
    models: list[str] = field(default_factory=list)
    thresholds: list[float] = field(default_factory=list)
    phrases: list[str] = field(default_factory=list)
    window_s: float = 12.0             # first and last window_s of a long transmission are checked at its end...
    stream: bool = True                # ...and the middle while it's being received (one CPU core while people talk)
    ncpu: int = 2
    melspec_model: str = ""            # default: fetched once into <data_dir>/models (checksum-pinned)
    embedding_model: str = ""

    def all_models(self) -> list[str]:
        return list(self.models) or ([self.model] if self.model else [])

    def all_phrases(self) -> list[str]:
        return list(self.phrases) or [self.phrase]


@dataclass
class Assistant:
    name: str = "Iris"
    # How speech-to-text may spell the name. Nothing is transmitted unless one of these is in the transcript.
    aliases: list[str] = field(default_factory=lambda: ["iris", "irus", "irys", "iras"])
    instructions_file: str = ""        # replace the built-in instructions entirely (see irisrf/prompt.py)
    extra_instructions: str = ""       # appended to the built-in instructions
    web_search: bool = True            # where the backend supports it
    role: str = ""                     # what people also call it on your frequency, e.g. "the club's helper"
    # A rename: the old name keeps working for a while, and callers using it get a one-line reminder of the new one
    former_name: str = ""
    former_aliases: list[str] = field(default_factory=list)   # spellings of the old name (default: former_name)

    def all_aliases(self) -> list[str]:
        old = list(self.former_aliases) or ([self.former_name.lower()] if self.former_name else [])
        return list(self.aliases) + old


@dataclass
class Limits:
    max_reply_s: float = 45.0
    rate_max: int = 15                 # answers per rate_window_s
    rate_window_s: float = 600.0
    rate_gap_s: float = 15.0           # least seconds between two answers
    follow_long_s: float = 45.0        # longer follow-ups without her name spoken to her are talk on the frequency
    follow_min_s: float = 0.6          # shorter follow-ups are skipped (a kerchunk); courtesy beeps are told by their tone
    name_wait_s: float = 6.0           # after a bare "Hey Iris", a transmission starting this soon is the question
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
    thinking: bool = True              # "computing" bleeps while the answer is being made (else silence)


@dataclass
class Tracker:
    enabled: bool = True
    # speech-to-text for callsign statistics and the transcript rescue: "backend" uses the pipeline's STT (or xAI's
    # / OpenAI's when a realtime backend is used), or name one: "xai", "openai", "faster_whisper", "none"
    stt: str = "backend"
    workers: int = 3
    min_s: float = 1.5
    verify: bool = True                # check heard callsigns against the FCC license data (callook.info)


@dataclass
class Announce:
    """Self-introductions: now and then, when the frequency has been quiet, the assistant says who it is and how to
    call it (then the station ID). Off by default; every value here can also be changed on the web page. It follows
    the on-air hours ([on_air]); "Play now" on the web page doesn't."""
    enabled: bool = False
    every_min: float = 120.0
    quiet_min: float = 15.0            # only after nothing was heard for this long
    greeting: str = ""                 # opens the introduction, e.g. "Welcome to the Anytown repeater!"
    chime: bool = True                 # the acknowledgement sound first
    weather: bool = False              # end with the forecast at the repeater site (needs [station] coords)
    times: list[str] = field(default_factory=list)   # local "HH:MM": once a day at each (then every_min is unused)
    text: str = ""                     # the whole introduction, in place of the built one ({phrase} and {name} filled in)


@dataclass
class OnAir:
    """On-air hours: when the assistant answers (wake word, follow-ups, transcript rescues) and introduces itself.
    Outside them it stays quiet. Also changeable on the web page (Settings, On-air hours)."""
    windows: list[list[str]] = field(default_factory=lambda: [["07:00", "22:00"]])   # local "HH:MM" pairs; may wrap midnight
    days: list[int] = field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])          # Monday = 0


@dataclass
class Guard:
    """The overnight guard: stricter rules inside its own time windows, for the hours when unlicensed jokers try to
    play with the assistant. Off by default (no windows). Inside a window:
    - callsign: it answers only when the question carries a callsign found in the FCC license data (a follow-up in a
      conversation opened with one counts); otherwise it asks once (per 10 minutes) for a callsign and stays quiet.
    - rate_max: at most this many answers per limits.rate_window_s (0: the usual limit).
    - trip_hits: this many filter hits (profanity, repeat-after-me, rule-breaking requests) within trip_min switch it
      off until the window ends, or until it's switched back on (web page). 0: never."""
    windows: list[list[str]] = field(default_factory=list)   # local "HH:MM" pairs; may wrap midnight
    days: list[int] = field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])          # Monday = 0 (the day it starts)
    callsign: bool = True
    rate_max: int = 6
    trip_hits: int = 3
    trip_min: float = 15.0
    announce_every_min: float = 0.0   # self-introductions inside the windows this far apart (0: the usual spacing);
    #                                   inside them the introduction also tells listeners a callsign is needed


@dataclass
class Chime:
    """Chiming in without being called, now and then, on what operators are saying (the background transcript).
    All off by default; each can be switched on the web page. Daytime only: never inside the overnight guard's
    windows or outside the on-air hours. It waits wait_s after the transmission and stays quiet if anyone else
    keys up first; at most one chime-in every gap_min, and it doesn't open conversation mode.
    - questions: an open factual question nobody answered ("I wonder how much snow Rangeley got").
    - corrections: a checkable fact stated clearly wrong (a date, a figure, a band edge): offered once, politely.
    - mentions: people talking about the assistant: one short friendly line."""
    questions: bool = False
    corrections: bool = False
    mentions: bool = False
    gap_min: float = 60.0              # least minutes between two chime-ins
    wait_s: float = 20.0               # after the transmission ends, nobody else may key up for this long
    check_gap_s: float = 180.0         # least seconds between two checks with the AI (each check costs a request)


@dataclass
class Clock:
    """The talking clock: near the top of the hour, when the frequency is quiet, the time and the weather at the repeater
    site right now (NWS; plus any warning, watch or advisory), then the station ID. Off by default; switched on, its
    hours and its wording are on the web page (Announcements). If no quiet moment comes within max_late_min after
    the hour, that hour is skipped rather than talking over anyone."""
    enabled: bool = False
    style: str = "friendly"            # "friendly": "Good morning! It's ten o'clock..."; "terse": "The time is 10 AM. 28 degrees..."
    windows: list[list[str]] = field(default_factory=lambda: [["07:00", "22:00"]])   # local "HH:MM" pairs
    quiet_s: float = 60.0              # nothing heard for this long before it speaks
    max_late_min: float = 10.0


@dataclass
class Usage:
    """The usage meter. Provider account usage (optional) needs admin/management keys, entered on the web page and
    kept in <data_dir>/secrets/provider-keys.json (mode 0600), never sent back to the page."""
    provider: bool = True              # show provider account usage when a key has been entered
    refresh_min: float = 15.0          # how often the provider figures are fetched
    xai_team_id: str = ""              # xAI: the team ID (default: asked from the key itself)


@dataclass
class Capture:
    """Private recordings, OFF by default: they contain other operators' voices (see docs/PRIVACY.md)."""
    demo: bool = False                 # each answered exchange (question + answer audio) in <data_dir>/demo
    wake: bool = False                 # wake word calls and near misses in <data_dir>/wakecap, for training
    wake_near: float = 0.2             # a transmission scoring this much without waking is kept as a near miss
    wake_max_s: float = 30.0           # longer transmissions: only the part around the wake word
    wake_keep: int = 5000              # per label; the oldest go first


@dataclass
class Stats:
    """The repeater_stats tool: the assistant can answer "when is the repeater busiest?", "who's on most?" and
    "what do people ask you about?" from what the node heard."""
    tool: bool = True
    say_callsigns: bool = False        # may it name the most-heard callsigns on the air? (opt-in)


@dataclass
class Feedback:
    """Requests and problem reports people leave on the air ("Hey Iris, make a note: ..."), listed on the web page."""
    enabled: bool = True
    max_per_day: int = 20


@dataclass
class Memory:
    """Things people ask it to remember about themselves ("Hey Iris, remember I'm on Sebago Lake"), kept under the
    callsign they say with it and used to be personal with them in a conversation. Opt-in by each person; the web
    page lists them for admins to delete; "forget me" deletes theirs and stops the sketches for that callsign."""
    enabled: bool = False
    # personality sketches from what stations say on the air (memory.py): a text model, OpenAI-compatible
    learn: bool = False
    model: str = "grok-4.7"
    api_base: str = "https://api.x.ai/v1"
    key_env: str = "XAI_API_KEY"
    key_file: str = ""                 # empty: the [backend.xai] key
    names: dict[str, str] = field(default_factory=dict)   # callsign -> first name, e.g. { W1ABC = "Dana" }


@dataclass
class Recap:
    """Net recaps on the air ("Hey Iris, recap the net"): check-ins, topics, opinions (recap.py). Keeps every
    transmission's transcript for ``keep_hours`` in recap.jsonl."""
    enabled: bool = False
    keep_hours: float = 24
    callers: list[str] = field(default_factory=list)   # who may ask, e.g. ["W1ABC"]; empty: anyone
    attribute: bool = False            # name who said what (callsigns) in the recap
    model: str = "grok-4.7"
    api_base: str = "https://api.x.ai/v1"
    key_env: str = "XAI_API_KEY"
    key_file: str = ""                 # empty: the [backend.xai] key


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
    announce: Announce = field(default_factory=Announce)
    on_air: OnAir = field(default_factory=OnAir)
    guard: Guard = field(default_factory=Guard)
    chime: Chime = field(default_factory=Chime)
    clock: Clock = field(default_factory=Clock)
    usage: Usage = field(default_factory=Usage)
    capture: Capture = field(default_factory=Capture)
    stats: Stats = field(default_factory=Stats)
    feedback: Feedback = field(default_factory=Feedback)
    memory: Memory = field(default_factory=Memory)
    recap: Recap = field(default_factory=Recap)
    plugins: dict[str, dict] = field(default_factory=dict)     # [plugins.<name>] sections (irisrf/plugins)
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
               "limits": Limits, "ack": Ack, "tracker": Tracker, "announce": Announce, "on_air": OnAir, "guard": Guard, "chime": Chime, "clock": Clock,
               "usage": Usage, "capture": Capture, "stats": Stats,
               "feedback": Feedback, "memory": Memory, "recap": Recap}
    for k, v in raw.items():
        if k in classes:
            setattr(cfg, k, _fill(classes[k], v, k))
        elif k == "backend":
            cfg.backend = dict(v)
        elif k == "plugins":
            if not all(isinstance(s, dict) for s in v.values()):
                raise ValueError("[plugins] holds one [plugins.<name>] section per plugin")
            cfg.plugins = {str(n): dict(s) for n, s in v.items()}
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
