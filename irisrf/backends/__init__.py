"""Backends: turn a question (audio) into an answer (audio + text) and report what was heard.

Chosen with ``[backend] type`` in the config:
  xai_realtime     xAI Grok voice agent (speech to speech)
  openai_realtime  OpenAI Realtime API (speech to speech)
  gemini_live      Google Gemini Live (not implemented yet)
  pipeline         speech-to-text -> language model -> text-to-speech, each chosen separately
"""

from __future__ import annotations

from ..config import Config, secret
from .base import Answer, AskContext, Backend, Speaker, Transcriber

__all__ = ["Answer", "AskContext", "Backend", "Speaker", "Transcriber", "make_backend", "make_transcriber"]


def make_backend(cfg: Config, log=None) -> Backend:
    b = cfg.backend
    kind = b.get("type", "xai_realtime")
    voice = b.get("voice", "")
    web = cfg.assistant.web_search
    if kind == "xai_realtime":
        from .realtime import XaiRealtime
        from .stt import XaiSTT
        from .tts import XaiTTS
        s = {"key_env": "XAI_API_KEY", **b.get("xai", {})}
        key = secret(s, "key")
        api = s.get("api_base", "https://api.x.ai/v1")
        url = s.get("url", "wss://api.x.ai/v1/realtime") + "?model=" + s.get("model", "grok-voice-latest")
        return XaiRealtime(url, key, voice or "ara", XaiTTS(key, api), XaiSTT(key, api), web_search=web,
                           warm=bool(s.get("warm", False)), debug=cfg.debug, log=log)
    if kind == "openai_realtime":
        from .realtime import OpenAIRealtime
        from .stt import OpenAISTT
        from .tts import OpenAITTS
        s = {"key_env": "OPENAI_API_KEY", **b.get("openai", {})}
        key = secret(s, "key")
        api = s.get("api_base", "https://api.openai.com/v1")
        model = s.get("model", "gpt-realtime")
        url = s.get("url", "wss://api.openai.com/v1/realtime") + "?model=" + model
        return OpenAIRealtime(url, key, voice or "marin", OpenAITTS(key, api, s.get("tts_model", "gpt-4o-mini-tts")),
                              OpenAISTT(key, api, s.get("stt_model", "gpt-4o-mini-transcribe")),
                              warm=bool(s.get("warm", False)), debug=cfg.debug, log=log, model=model,
                              transcription_model=s.get("transcription_model", "gpt-4o-mini-transcribe"))
    if kind == "gemini_live":
        from .gemini_live import GeminiLive
        return GeminiLive(cfg)
    if kind == "pipeline":
        from .llm import AnthropicLLM, make_llm
        from .pipeline import PipelineBackend
        from .stt import make_stt
        from .tts import make_tts
        llm = make_llm(b.get("llm", {}), web_search=web, log=log)
        return PipelineBackend(make_stt(b.get("stt", {})), llm, make_tts(b.get("tts", {})), voice,
                               web_search=isinstance(llm, AnthropicLLM) and llm.web_search)
    raise ValueError(f"unknown backend type: {kind!r}")


def make_transcriber(cfg: Config, backend: Backend) -> Transcriber | None:
    """Speech-to-text for the callsign tracker and the transcript rescue (``[tracker] stt``)."""
    which = cfg.tracker.stt
    if not cfg.tracker.enabled or which == "none":
        return None
    if which == "backend":
        return backend.transcriber()
    from .stt import make_stt
    return make_stt({"provider": which, **cfg.backend.get("tracker_stt", {})})
