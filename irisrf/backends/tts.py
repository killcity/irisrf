"""Text-to-speech providers: xAI, OpenAI (or any OpenAI-compatible speech server), local Piper.

Piper is run as a separate program (``piper --model ... --output_file ...``, text on stdin). The current Piper
package (piper-tts) is GPL-3.0, so IrisRF never imports it; install it yourself if you want local TTS.
"""

from __future__ import annotations

import os
import subprocess
import tempfile

import numpy as np

from ..audio import RATE, read_wav, resample
from ..config import secret
from .base import Speaker
from .http import bearer, get_json, post_json_raw

OPENAI_VOICES = ["alloy", "ash", "ballad", "cedar", "coral", "echo", "fable", "marin", "nova", "onyx", "sage",
                 "shimmer", "verse"]


def _to8k(wav: bytes) -> np.ndarray:
    x, sr = read_wav(wav)
    return resample(x, sr, RATE)


class XaiTTS(Speaker):
    def __init__(self, key: str, base_url: str = "https://api.x.ai/v1", language: str = "en", timeout: float = 20.0):
        self.key, self.base_url, self.language, self.timeout = key, base_url.rstrip("/"), language, timeout
        self._voices: list[dict] | None = None

    def speak(self, text: str, voice: str) -> np.ndarray:
        body = {"text": text, "voice_id": voice, "language": self.language,   # "language" is required
                "output_format": {"codec": "wav", "sample_rate": RATE}}
        return _to8k(post_json_raw(f"{self.base_url}/tts", body, bearer(self.key), self.timeout))

    def voices(self) -> list[dict]:
        if self._voices is None:
            try:
                v = get_json(f"{self.base_url}/tts/voices", bearer(self.key))["voices"]
                self._voices = [{"id": a["voice_id"], "name": a["name"], "gender": a.get("gender", "")} for a in v]
            except Exception:
                return []
        return self._voices


class OpenAITTS(Speaker):
    """POST /audio/speech (WAV). Works with OpenAI-compatible speech servers too (e.g. a local Kokoro server)."""

    def __init__(self, key: str, base_url: str = "https://api.openai.com/v1", model: str = "gpt-4o-mini-tts",
                 voices: list[str] | None = None, timeout: float = 30.0):
        self.key, self.base_url, self.model, self.timeout = key, base_url.rstrip("/"), model, timeout
        self._voices = voices or OPENAI_VOICES

    def speak(self, text: str, voice: str) -> np.ndarray:
        body = {"model": self.model, "voice": voice, "input": text, "response_format": "wav"}
        return _to8k(post_json_raw(f"{self.base_url}/audio/speech", body, bearer(self.key), self.timeout))

    def voices(self) -> list[dict]:
        return [{"id": v, "name": v.capitalize(), "gender": ""} for v in self._voices]


class PiperTTS(Speaker):
    """Local Piper voices. ``voices`` maps a voice id (shown on the web page) to a .onnx voice model file.

    Check each Piper voice's MODEL_CARD for its license before you use it on the air: they differ per voice.
    """

    def __init__(self, voices: dict[str, str], command: str = "piper", timeout: float = 30.0,
                 extra_args: list[str] | None = None):
        if not voices:
            raise ValueError("piper: no voices configured")
        self.models, self.command, self.timeout = voices, command, timeout
        self.extra_args = extra_args or []

    def speak(self, text: str, voice: str) -> np.ndarray:
        model = self.models.get(voice) or next(iter(self.models.values()))
        fd, out = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            subprocess.run([*self.command.split(), "--model", model, "--output_file", out, *self.extra_args],
                           input=text.encode(), check=True, capture_output=True, timeout=self.timeout)
            with open(out, "rb") as f:
                return _to8k(f.read())
        finally:
            os.remove(out)

    def voices(self) -> list[dict]:
        return [{"id": k, "name": k, "gender": ""} for k in self.models]


def make_tts(section: dict) -> Speaker:
    p = section.get("provider", "")
    if p == "xai":
        return XaiTTS(secret({"key_env": "XAI_API_KEY", **section}, "key"), section.get("base_url", "https://api.x.ai/v1"),
                      section.get("language", "en"))
    if p == "openai":
        return OpenAITTS(secret({"key_env": "OPENAI_API_KEY", **section}, "key", required=False),
                         section.get("base_url", "https://api.openai.com/v1"), section.get("model", "gpt-4o-mini-tts"),
                         section.get("voices"))
    if p == "piper":
        return PiperTTS(dict(section.get("voices", {})), section.get("command", "piper"),
                        extra_args=list(section.get("extra_args", [])))
    raise ValueError(f"unknown text-to-speech provider: {p!r}")
