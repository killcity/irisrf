"""Speech-to-speech backends over an OpenAI-Realtime-style websocket API.

xAI's voice agent API (wss://api.x.ai/v1/realtime) is modeled on OpenAI's Realtime API, so one client serves both;
the subclasses differ only in the session settings and the audio rate.

The exchange for one question (no server-side voice activity detection, ``turn_detection`` null):
  session.update -> wait for session.updated (settings sent before it are not applied yet)
  input_audio_buffer.append (the whole transmission) -> input_audio_buffer.commit -> response.create
  <- conversation.item.input_audio_transcription.completed   (what it heard: the name check, the chirp)
  <- response.output_audio.delta / response.output_audio_transcript.delta
  <- response.function_call_arguments.done -> we run lookup_callsign, send function_call_output + response.create
  <- response.done (one per response; done when there is one more than the tool calls we answered)

Timeouts: nothing back within 8 s means there is nothing to answer (noise, a beep: the model may never reply);
once it is answering, 20 s overall. An empty input transcript ends the exchange at once.
"""

from __future__ import annotations

import asyncio
import base64
import json
import threading
import time

import numpy as np

from .. import callsign, functions
from ..audio import RATE, resample
from .base import EMPTY, Answer, AskContext, Backend, Speaker, Transcriber, add_usage, run_later

START_TIMEOUT_S = 8.0
TOTAL_TIMEOUT_S = 20.0
SEARCH_TIMEOUT_S = 45.0   # while it searches the web or runs a tool (12-15 18:24: a search took ~39 s)


class SlowAnswer(TimeoutError):
    """It began answering but didn't finish in time. Asking again would only start the wait over: not retried."""
LATE_TRANSCRIPT_S = 3.0   # OpenAI may send the input transcript after the answer: wait this long for it
RETRY_MIN_S = 1.5         # shorter transmissions with no reply are beeps or kerchunks: not asked again
WARM_MAX_S = 600          # a ready connection older than this is replaced (servers end idle ones at ~900 s)


class RealtimeBackend(Backend):
    rate = RATE                   # audio rate of the API (both directions)

    def __init__(self, url: str, key: str, voice: str, speaker: Speaker, stt: Transcriber | None = None,
                 web_search: bool = False, warm: bool = False, debug: bool = False,
                 callook_url: str = callsign.CALLOOK_URL, log=None):
        super().__init__(voice)
        self.url, self.key, self.speaker, self.stt = url, key, speaker, stt
        self.web_search, self.warm, self.debug, self.callook_url = web_search, warm, debug, callook_url
        self.log = log or (lambda *a: None)
        self.base_instructions = ""
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, daemon=True, name="realtime").start()
        self._fut = None
        self._born = 0.0

    # ---- what the subclasses define ----
    def session(self, instructions: str) -> dict:
        raise NotImplementedError

    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.key}"}

    # ---- connection ----
    async def _configure(self, ws, instructions: str) -> None:
        await ws.send(json.dumps({"type": "session.update", "session": self.session(instructions)}))
        while True:  # wait until the settings are taken
            e = json.loads(await asyncio.wait_for(ws.recv(), 8))
            if self.debug:
                print("<", e.get("type"), json.dumps(e)[:300])
            if e.get("type") == "session.updated":
                return
            if e.get("type") == "error":
                raise RuntimeError(json.dumps(e)[:400])

    async def _connect(self):
        import websockets
        ws = await websockets.connect(self.url, additional_headers=self.headers(), max_size=None)
        await self._configure(ws, self.base_instructions)
        return ws

    def _take(self):
        """A configured connection: the warm one if it is fresh and open, else a new one."""
        run = asyncio.run_coroutine_threadsafe
        if not self.warm:
            return run(self._connect(), self._loop).result(15)
        f, fresh = self._fut, time.time() - self._born < WARM_MAX_S
        self._fut = None
        if f is not None and f.done() and not f.exception():
            ws = f.result()
            state = getattr(ws, "state", 1)
            if fresh and (state == 1 or str(state).endswith("OPEN")):
                return ws
            run(ws.close(), self._loop)
        return run(self._connect(), self._loop).result(15)

    def keep_ready(self) -> None:
        """Warm mode: keep one configured connection open between questions, so a question doesn't wait ~1 s.
        Off by default: providers may bill connected minutes even when idle."""
        if not self.warm:
            return
        f = self._fut
        if f is None or time.time() - self._born > WARM_MAX_S or (f.done() and f.exception()):
            if f is not None and f.done() and not f.exception():
                asyncio.run_coroutine_threadsafe(f.result().close(), self._loop)
            self._fut, self._born = asyncio.run_coroutine_threadsafe(self._connect(), self._loop), time.time()

    # ---- one question ----
    def ask(self, pcm8k: np.ndarray, ctx: AskContext) -> Answer:
        """One question. If the service sends nothing back at all, or the connection fails, it's asked once more on a
        new connection (12-14 20:51: a follow-up got no reply at all, likely a connection the server had dropped)."""
        run = asyncio.run_coroutine_threadsafe
        if ctx.on_slow:                       # "Checking on that" once per question, not once per attempt
            first_slow, slow_done = ctx.on_slow, []

            def once() -> None:
                if not slow_done:
                    slow_done.append(1)
                    first_slow()
            ctx.on_slow = once
        try:
            for attempt in (1, 2):
                try:
                    ws = self._take() if attempt == 1 else run(self._connect(), self._loop).result(15)
                    ans = run(self._ask_on(ws, pcm8k, ctx), self._loop).result(SEARCH_TIMEOUT_S + START_TIMEOUT_S + 5)
                except Exception as e:
                    if attempt == 2 or isinstance(e, SlowAnswer):
                        raise
                    self.log("the AI service failed, asking again on a new connection:", repr(e)[:120])
                    continue
                if attempt == 1 and ans.silent and len(pcm8k) >= int(RETRY_MIN_S * RATE):
                    self.log("no reply at all from the AI service: asking again on a new connection")
                    continue
                return ans
            raise RuntimeError("unreachable")
        finally:
            self.keep_ready()

    async def _ask_on(self, ws, pcm8k: np.ndarray, ctx: AskContext) -> Answer:
        audio: list[np.ndarray] = []
        text: list[str] = []
        heard: str | None = None
        names: dict[str, str] = {}     # call_id / item_id -> function name
        tools: list[str] = []          # the function tools it called (usage meter)
        silent = False                 # nothing came back at all
        answering = False              # on_answering called (once)
        pending = False                # words came before the transcript: the chirp waits for ctx.for_it

        def is_answering() -> None:
            nonlocal answering, pending
            if answering or not ctx.on_answering:
                return
            if ctx.for_it is not None and heard is None:
                pending = True
                return
            if ctx.for_it is not None and not ctx.for_it(heard or ""):
                return
            answering = True
            run_later(ctx.on_answering)
        usage: dict = {}               # token counts, summed over the responses (when the provider sends them)
        try:
            if ctx.instructions != self.base_instructions:
                await self._configure(ws, ctx.instructions)
            b = resample(pcm8k, RATE, self.rate).astype(np.int16).tobytes()
            chunk = int(self.rate * 0.2) * 2   # 200 ms per message
            for i in range(0, len(b), chunk):
                await ws.send(json.dumps({"type": "input_audio_buffer.append",
                                          "audio": base64.b64encode(b[i:i + chunk]).decode()}))
            await ws.send(json.dumps({"type": "input_audio_buffer.commit"}))
            await ws.send(json.dumps({"type": "response.create"}))
            started = slow_said = finished = searching = False
            t_sent = time.time()
            t_done = 0.0
            calls_made = dones = 0
            while True:
                if (ctx.on_slow and not slow_said and not finished and time.time() - t_sent > ctx.slow_s
                        and ctx.called(heard or "")):
                    slow_said = True   # it's taking a while (usually a web search): say so on the air
                    run_later(ctx.on_slow)
                if finished and (heard is not None or time.time() - t_done > LATE_TRANSCRIPT_S):
                    break
                try:
                    e = json.loads(await asyncio.wait_for(ws.recv(), 0.5))
                except TimeoutError:
                    waited = time.time() - t_sent
                    if not started and heard is None and not audio and waited > START_TIMEOUT_S:
                        silent = True
                        break   # no reply at all: a kerchunk, a beep, noise... or a dead connection (retried)
                    limit = START_TIMEOUT_S if not started else SEARCH_TIMEOUT_S if searching else TOTAL_TIMEOUT_S
                    if not finished and waited > limit:
                        if started:
                            raise SlowAnswer(f"no finished answer after {waited:.0f}s") from None
                        raise
                    continue
                t = e.get("type", "")
                if self.debug and "delta" not in t:
                    print("<", t, json.dumps(e)[:300])
                if t == "response.created":
                    started = True
                elif t in ("response.output_audio.delta", "response.audio.delta"):
                    audio.append(np.frombuffer(base64.b64decode(e["delta"]), np.int16))
                elif t in ("response.output_audio_transcript.delta", "response.audio_transcript.delta"):
                    text.append(e.get("delta", ""))
                    so_far = "".join(text).strip().upper()
                    if so_far and not "SKIP".startswith(so_far[:4]):
                        is_answering()    # words, not SKIP: it's answering this one
                elif t == "conversation.item.input_audio_transcription.completed":
                    heard = e.get("transcript", "") or ""
                    if ctx.on_heard and (ctx.followup or ctx.called(heard)):
                        run_later(ctx.on_heard)   # it heard its name: the chirp
                    if pending:
                        is_answering()
                    if not heard.strip():
                        break  # no words in it (a beep, an ID, noise): nothing to answer, and it may never reply
                elif t in ("response.output_item.added", "response.output_item.done"):
                    item = e.get("item") or {}
                    if t == "response.output_item.added" and item.get("type") not in (None, "message"):
                        searching = True  # a web search or a tool: it may take a while
                        is_answering()    # ...and it's working on an answer
                    if item.get("type") == "function_call":
                        names[item.get("call_id", "")] = names[item.get("id", "")] = item.get("name", "")
                elif t == "response.function_call_arguments.done":
                    name = e.get("name") or names.get(e.get("call_id", "")) or names.get(e.get("item_id", ""))
                    tools.append(name or "unknown")
                    extra = functions.find(self.extra_tools, name)
                    if name == callsign.TOOL_NAME:
                        res = await asyncio.get_running_loop().run_in_executor(
                            None, callsign.run_tool, e.get("arguments"), self.callook_url, heard)
                        self.log("callsign lookup:", json.dumps(res)[:160])
                    elif extra is not None:
                        res = await asyncio.get_running_loop().run_in_executor(
                            None, functions.call, extra, e.get("arguments"), heard or "")
                        self.log(f"{name}:", json.dumps(res)[:160])
                    else:
                        res = {"error": "unknown tool"}
                    await ws.send(json.dumps({"type": "conversation.item.create", "item": {
                        "type": "function_call_output", "call_id": e.get("call_id"), "output": json.dumps(res)}}))
                    await ws.send(json.dumps({"type": "response.create"}))
                    calls_made += 1
                    t_sent = time.time()
                elif t == "error":
                    raise RuntimeError(json.dumps(e)[:400])
                elif t == "response.done":
                    # OpenAI documents response.usage {input_tokens, output_tokens, total_tokens}; whether xAI sends
                    # the same object is not documented (not verified): counted only when present.
                    u = (e.get("response") or {}).get("usage") or {}
                    add_usage(usage, u.get("input_tokens"), u.get("output_tokens"), u.get("total_tokens"))
                    dones += 1
                    if dones > calls_made:
                        finished, t_done = True, time.time()
        finally:
            await ws.close()
        out = resample(np.concatenate(audio), self.rate, RATE) if audio else EMPTY
        return Answer(out, "".join(text).strip(), heard or "", tools, usage, silent)

    def speak(self, text: str) -> np.ndarray:
        return self.speaker.speak(text, self.voice)

    def voices(self) -> list[dict]:
        return self.speaker.voices() or super().voices()

    def transcriber(self) -> Transcriber | None:
        return self.stt

    def close(self) -> None:
        self._loop.call_soon_threadsafe(self._loop.stop)


class XaiRealtime(RealtimeBackend):
    """xAI's Grok voice agent: 8 kHz PCM in and out (no resampling), built-in web search."""

    name = "xai_realtime"
    supports_web_search = True
    rate = 8000

    def session(self, instructions: str) -> dict:
        tools = (([{"type": "web_search"}] if self.web_search else []) + [callsign.REALTIME_TOOL]
                 + [t.realtime() for t in self.extra_tools])
        return {"voice": self.voice, "instructions": instructions, "turn_detection": {"type": None},
                "reasoning": {"effort": "none"}, "tools": tools,
                "audio": {"input": {"format": {"type": "audio/pcm", "rate": self.rate}},
                          "output": {"format": {"type": "audio/pcm", "rate": self.rate}}}}


class OpenAIRealtime(RealtimeBackend):
    """OpenAI's Realtime API (gpt-realtime). PCM is 24 kHz: resampled from and to 8 kHz here. No built-in web
    search; input transcription must be switched on (the name check needs it)."""

    name = "openai_realtime"
    rate = 24000

    def __init__(self, *a, model: str = "gpt-realtime", transcription_model: str = "gpt-4o-mini-transcribe", **kw):
        super().__init__(*a, **kw)
        self.model, self.transcription_model = model, transcription_model

    def session(self, instructions: str) -> dict:
        return {"type": "realtime", "model": self.model, "instructions": instructions,
                "output_modalities": ["audio"], "tools": [callsign.REALTIME_TOOL] + [t.realtime() for t in self.extra_tools],
                "tool_choice": "auto",
                "audio": {"input": {"format": {"type": "audio/pcm", "rate": self.rate}, "turn_detection": None,
                                    "transcription": {"model": self.transcription_model, "language": "en"}},
                          "output": {"format": {"type": "audio/pcm", "rate": self.rate}, "voice": self.voice}}}
