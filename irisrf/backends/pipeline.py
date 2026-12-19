"""The pipeline backend: speech-to-text -> language model -> text-to-speech, each one pluggable.

Unlike the speech-to-speech backends it knows the transcript before asking the model, so a transmission without
the assistant's name costs only the transcription (no model call, no speech).
"""

from __future__ import annotations

import threading
import time

import numpy as np

from ..audio import wav_bytes
from .base import EMPTY, Answer, AskContext, Backend, Speaker, Transcriber, run_later
from .llm import LLM


class PipelineBackend(Backend):
    name = "pipeline"

    def __init__(self, stt: Transcriber, llm: LLM, tts: Speaker, voice: str = "", web_search: bool = False):
        super().__init__(voice)
        self.stt, self.llm, self.tts = stt, llm, tts
        self.supports_web_search = web_search

    def ask(self, pcm8k: np.ndarray, ctx: AskContext) -> Answer:
        t0 = time.time()
        heard = self.stt.transcribe(wav_bytes(pcm8k)).strip()
        named = ctx.called(heard)
        if heard and (ctx.followup or named):
            run_later(ctx.on_heard)             # its name is in it: the chirp
        if not heard:
            return Answer(EMPTY, "", "")
        if not ctx.followup and not named:
            return Answer(EMPTY, "", heard)     # a false wake: don't spend a model call on it
        if ctx.followup and ctx.for_it is not None and not ctx.for_it(heard):
            return Answer(EMPTY, "", heard)     # talk about it, not to it: no model call either
        timer = None
        if ctx.on_slow is not None and named:
            timer = threading.Timer(max(0.0, ctx.slow_s - (time.time() - t0)), ctx.on_slow)
            timer.daemon = True
            timer.start()
        try:
            kw: dict = {"tools": self.extra_tools} if self.extra_tools else {}
            meter: dict = {}
            if getattr(self.llm, "metered", False):
                kw["meter"] = meter
            text = self.llm.chat(ctx.instructions, heard, **kw)
            tools, usage = list(meter.get("tools") or []), dict(meter.get("usage") or {})
            if not text or (ctx.accept_text is not None and not ctx.accept_text(text)):
                return Answer(EMPTY, text, heard, tools, usage)
            audio = self.tts.speak(text, self.voice)
        finally:
            if timer is not None:
                timer.cancel()
        return Answer(audio, text, heard, tools, usage)

    def speak(self, text: str) -> np.ndarray:
        return self.tts.speak(text, self.voice)

    def voices(self) -> list[dict]:
        return self.tts.voices() or super().voices()

    def transcriber(self) -> Transcriber:
        return self.stt
