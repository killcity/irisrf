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


@dataclass
class AskContext:
    instructions: str
    followup: bool = False
    # called with no arguments, on a worker thread:
    on_slow: Callable[[], None] | None = None     # answer not ready after slow_s and its name was heard
    on_heard: Callable[[], None] | None = None    # its name was heard (or a follow-up): play the chirp now
    called: Callable[[str], bool] = lambda text: True   # does a transcript contain the assistant's name?
    slow_s: float = 2.5
    # pipeline only: return False to skip text-to-speech for an answer that won't be transmitted anyway
    accept_text: Callable[[str], bool] | None = None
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
