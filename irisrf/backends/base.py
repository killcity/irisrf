"""The interface every backend implements.

A backend takes the question audio (8 kHz int16, the whole transmission, wake phrase included) and returns the
answer audio (8 kHz int16), the answer text and the transcript of what it heard. The engine (engine.py) decides from
the transcript whether anything is transmitted at all, so a backend must always return the transcript.
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

EMPTY = np.zeros(0, np.int16)


@dataclass
class Answer:
    audio: np.ndarray = field(default_factory=lambda: EMPTY)
    text: str = ""
    heard: str = ""
    # for the usage meter: the function tools it called, and token counts when the provider reports them
    # ({"input_tokens", "output_tokens", "total_tokens"}; empty when it doesn't)
    tools: list[str] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    silent: bool = False      # the service sent nothing back at all (no transcript, no reply): worth one retry


def add_usage(total: dict, input_tokens=None, output_tokens=None, total_tokens=None) -> None:
    """Add one response's token counts to a running total (None: not reported)."""
    for k, v in (("input_tokens", input_tokens), ("output_tokens", output_tokens), ("total_tokens", total_tokens)):
        if isinstance(v, int | float):
            total[k] = total.get(k, 0) + int(v)
    if "total_tokens" not in total and ("input_tokens" in total or "output_tokens" in total):
        total["total_tokens"] = total.get("input_tokens", 0) + total.get("output_tokens", 0)


@dataclass
class AskContext:
    instructions: str
    followup: bool = False
    # called with no arguments, on a worker thread:
    on_slow: Callable[[], None] | None = None     # answer not ready after slow_s and its name was heard
    on_heard: Callable[[], None] | None = None    # its name was heard (or a follow-up): play the chirp now
    # a follow-up turned out to be for it: its reply began with words (not SKIP) or it started a search or tool
    on_answering: Callable[[], None] | None = None
    called: Callable[[str], bool] = lambda text: True   # does a transcript contain the assistant's name?
    slow_s: float = 2.5
    # pipeline only: return False to skip text-to-speech for an answer that won't be transmitted anyway
    accept_text: Callable[[str], bool] | None = None
    # a follow-up only: False when the transcript is talk ABOUT it, not to it (no chirp, no reply aired)
    for_it: Callable[[str], bool] | None = None
    log: Callable[..., None] = lambda *a: None


class Transcriber(ABC):
    """Speech to text (used by the pipeline backend and by the callsign tracker)."""

    @abstractmethod
    def transcribe(self, wav: bytes) -> str: ...


class Speaker(ABC):
    """Text to speech."""

    @abstractmethod
    def speak(self, text: str, voice: str) -> np.ndarray:
        """8 kHz int16 audio."""

    def voices(self) -> list[dict]:
        return []


class Backend(ABC):
    name = "backend"
    supports_web_search = False

    def __init__(self, voice: str = ""):
        self.voice = voice
        self.extra_tools: list = []   # functions.Tool, besides the built-in callsign lookup (set by the engine)

    @abstractmethod
    def ask(self, pcm8k: np.ndarray, ctx: AskContext) -> Answer: ...

    @abstractmethod
    def speak(self, text: str) -> np.ndarray:
        """A fixed sentence in the current voice (station ID, "Checking on that."): 8 kHz int16."""

    def voices(self) -> list[dict]:
        """[{"id", "name", "gender"}] for the web page's voice list."""
        return [{"id": self.voice, "name": self.voice, "gender": ""}]

    def transcriber(self) -> Transcriber | None:
        """The speech-to-text this backend's provider offers (for the tracker's "backend" setting)."""
        return None

    def keep_ready(self) -> None:  # noqa: B027  (optional hook)
        """Called often from the main loop (e.g. to keep a warm connection)."""
        return None

    def close(self) -> None:  # noqa: B027  (optional hook)
        return None


def run_later(fn: Callable[[], None] | None) -> None:
    if fn is not None:
        threading.Thread(target=fn, daemon=True).start()
