"""Speech-to-text providers: xAI, OpenAI (or any OpenAI-compatible transcription server), local faster-whisper."""

from __future__ import annotations

from ..audio import read_wav, resample
from ..config import secret
from .base import Transcriber
from .http import bearer, post_multipart


class XaiSTT(Transcriber):
    def __init__(self, key: str, base_url: str = "https://api.x.ai/v1", language: str = "en", timeout: float = 20.0):
        self.key, self.base_url, self.language, self.timeout = key, base_url.rstrip("/"), language, timeout

    def transcribe(self, wav: bytes) -> str:
        r = post_multipart(f"{self.base_url}/stt", {"language": self.language}, "file", "audio.wav", wav,
                           headers=bearer(self.key), timeout=self.timeout)
        return r.get("text", "")


class OpenAISTT(Transcriber):
    """POST /audio/transcriptions. Also works with OpenAI-compatible servers (e.g. a local faster-whisper server)."""

    def __init__(self, key: str, base_url: str = "https://api.openai.com/v1", model: str = "gpt-4o-mini-transcribe",
                 language: str = "en", timeout: float = 20.0):
        self.key, self.base_url, self.model = key, base_url.rstrip("/"), model
        self.language, self.timeout = language, timeout

    def transcribe(self, wav: bytes) -> str:
        r = post_multipart(f"{self.base_url}/audio/transcriptions",
                           {"model": self.model, "language": self.language, "response_format": "json"},
                           "file", "audio.wav", wav, headers=bearer(self.key), timeout=self.timeout)
        return r.get("text", "")


class FasterWhisperSTT(Transcriber):
    """Local Whisper with faster-whisper (pip install irisrf[whisper]). The model downloads on first use.

    On a Raspberry Pi 5, "tiny.en"/"base.en" with compute_type "int8" are usable; on a PC with an NVIDIA GPU use
    "small.en" or better with device "cuda".
    """

    def __init__(self, model: str = "base.en", device: str = "auto", compute_type: str = "int8",
                 language: str = "en", cpu_threads: int = 0):
        from faster_whisper import WhisperModel
        self.model = WhisperModel(model, device=device, compute_type=compute_type, cpu_threads=cpu_threads)
        self.language = language

    def transcribe(self, wav: bytes) -> str:
        x, sr = read_wav(wav)
        x16 = resample(x, sr, 16000).astype("float32") / 32768.0
        segments, _ = self.model.transcribe(x16, language=self.language, beam_size=1, vad_filter=False)
        return " ".join(s.text.strip() for s in segments).strip()


def make_stt(section: dict) -> Transcriber:
    """From a config section: provider = "xai" | "openai" | "faster_whisper" (plus that provider's settings)."""
    p = section.get("provider", "")
    if p == "xai":
        return XaiSTT(secret({"key_env": "XAI_API_KEY", **section}, "key"),
                      section.get("base_url", "https://api.x.ai/v1"), section.get("language", "en"))
    if p == "openai":
        return OpenAISTT(secret({"key_env": "OPENAI_API_KEY", **section}, "key", required=False),
                         section.get("base_url", "https://api.openai.com/v1"),
                         section.get("model", "gpt-4o-mini-transcribe"), section.get("language", "en"))
    if p == "faster_whisper":
        return FasterWhisperSTT(section.get("model", "base.en"), section.get("device", "auto"),
                                section.get("compute_type", "int8"), section.get("language", "en"),
                                int(section.get("cpu_threads", 0)))
    raise ValueError(f"unknown speech-to-text provider: {p!r}")
