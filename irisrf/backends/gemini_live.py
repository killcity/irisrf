"""Google Gemini Live API backend: NOT IMPLEMENTED YET (an outline for contributors).

Plan (BidiGenerateContent over a websocket, wss://generativelanguage.googleapis.com/ws/
google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key=...):

1. Send a ``setup`` message: model (a Live-capable model), ``generationConfig.responseModalities = ["AUDIO"]``,
   ``speechConfig`` with the voice, ``systemInstruction`` = ctx.instructions, ``tools`` = a function declaration
   for lookup_callsign (callsign.TOOL_PARAMETERS) and optionally ``googleSearch``, ``inputAudioTranscription`` {} and
   ``outputAudioTranscription`` {} (we need both transcripts). Disable automatic activity detection
   (``realtimeInputConfig.automaticActivityDetection.disabled = true``) and wait for ``setupComplete``.
2. Send ``realtimeInput`` with ``activityStart``, the audio as 16 kHz PCM (``audio/pcm;rate=16000``, base64) in
   chunks, then ``activityEnd``.
3. Read ``serverContent``: ``inputTranscription.text`` -> heard (call ctx.on_heard if ctx.called(heard)),
   ``modelTurn.parts[].inlineData`` -> 24 kHz PCM answer audio, ``outputTranscription.text`` -> answer text,
   ``turnComplete`` -> done. ``toolCall.functionCalls`` -> run callsign.run_tool, reply with ``toolResponse``.
4. Same timeouts and slow-answer callback as realtime.py; resample to 8 kHz.
5. speak(): use any Speaker (e.g. tts.OpenAITTS against a compatible server) for the fixed clips.
"""

from __future__ import annotations

from .base import Backend


class GeminiLive(Backend):
    name = "gemini_live"

    def __init__(self, *a, **kw):
        raise NotImplementedError("the gemini_live backend is not implemented yet (see irisrf/backends/gemini_live.py)")

    def ask(self, pcm8k, ctx):  # pragma: no cover
        raise NotImplementedError

    def speak(self, text):  # pragma: no cover
        raise NotImplementedError
