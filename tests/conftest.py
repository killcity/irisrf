"""Shared test fixtures: a mock HTTP server and a mock OpenAI-Realtime-style websocket server.

Nothing in the test suite talks to a real service or needs an API key.
"""

from __future__ import annotations

import asyncio
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest


class MockHTTP:
    """routes: {(method, path): fn(body: bytes, headers) -> (status, content_type, bytes | dict)}"""

    def __init__(self):
        self.routes: dict = {}
        self.requests: list[tuple[str, str, dict, bytes]] = []
        mock = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _do(self, method):
                n = int(self.headers.get("Content-Length", "0") or 0)
                body = self.rfile.read(n) if n else b""
                mock.requests.append((method, self.path, dict(self.headers), body))
                fn = mock.routes.get((method, self.path.split("?")[0]))
                if fn is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                status, ctype, out = fn(body, self.headers)
                if isinstance(out, (dict, list)):
                    out = json.dumps(out).encode()
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def do_GET(self):
                self._do("GET")

            def do_POST(self):
                self._do("POST")

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def json_bodies(self, path: str) -> list[dict]:
        return [json.loads(b) for m, p, h, b in self.requests if p.split("?")[0] == path]


@pytest.fixture
def http():
    m = MockHTTP()
    yield m
    m.srv.shutdown()


class MockRealtime:
    """A websocket server speaking the OpenAI-Realtime-style protocol that xAI's voice API also uses.

    Behavior per connection: session.update -> session.updated; after commit + response.create it sends the input
    transcript (unless ``transcript_after``), then either a function call (``tool_call`` = arguments JSON) and waits
    for function_call_output + response.create, then the answer audio (``answer_rate`` Hz, ``answer_s`` long) and
    transcript, then response.done.
    """

    def __init__(self, transcript="hey iris what is ohms law", answer="Voltage equals current times resistance.",
                 answer_rate=8000, answer_s=1.0, tool_call=None, transcript_after=False, usage=None, silent=False):
        self.transcript, self.answer, self.answer_rate, self.answer_s = transcript, answer, answer_rate, answer_s
        self.silent = silent  # never reply to response.create (what xAI does with a kerchunk)
        self.search_s = 0.0   # >0: a web search that takes this long before the answer
        self.connections = 0
        self.usage = usage   # sent in each response.done as response.usage (None: not sent)
        self.tool_call, self.transcript_after = tool_call, transcript_after
        self.sessions: list[dict] = []
        self.received_audio = bytearray()
        self.tool_outputs: list[dict] = []
        self.headers: list[dict] = []
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.port = asyncio.run_coroutine_threadsafe(self._start(), self.loop).result(5)
        self.url = f"ws://127.0.0.1:{self.port}/v1/realtime"

    async def _start(self):
        import websockets
        self.server = await websockets.serve(self._conn, "127.0.0.1", 0)
        return self.server.sockets[0].getsockname()[1]

    async def _conn(self, ws):
        self.headers.append(dict(ws.request.headers))
        self.connections += 1
        responses = 0
        async for raw in ws:
            e = json.loads(raw)
            t = e["type"]
            if t == "session.update":
                self.sessions.append(e["session"])
                await ws.send(json.dumps({"type": "session.updated", "session": e["session"]}))
            elif t == "input_audio_buffer.append":
                self.received_audio += base64.b64decode(e["audio"])
            elif t == "conversation.item.create":
                self.tool_outputs.append(e["item"])
            elif t == "response.create":
                responses += 1
                if self.silent:
                    continue
                await ws.send(json.dumps({"type": "response.created"}))
                if responses == 1 and not self.transcript_after:
                    await ws.send(json.dumps({"type": "conversation.item.input_audio_transcription.completed",
                                              "transcript": self.transcript}))
                    if not self.transcript.strip():
                        continue
                if responses == 1 and self.tool_call is not None:
                    await ws.send(json.dumps({"type": "response.output_item.added", "item": {
                        "type": "function_call", "id": "item1", "call_id": "call1", "name": "lookup_callsign"}}))
                    await ws.send(json.dumps({"type": "response.function_call_arguments.done", "item_id": "item1",
                                              "call_id": "call1", "arguments": self.tool_call}))
                    await ws.send(json.dumps(self._done()))
                    continue
                if self.search_s:
                    await ws.send(json.dumps({"type": "response.output_item.added",
                                              "item": {"type": "web_search_call", "id": "ws1"}}))
                    await asyncio.sleep(self.search_s)
                n = int(self.answer_rate * self.answer_s)
                pcm = (np.sin(np.arange(n) * 2 * np.pi * 440 / self.answer_rate) * 8000).astype(np.int16).tobytes()
                for i in range(0, len(pcm), 4800):
                    await ws.send(json.dumps({"type": "response.output_audio.delta",
                                              "delta": base64.b64encode(pcm[i:i + 4800]).decode()}))
                for w in self.answer.split(" "):
                    await ws.send(json.dumps({"type": "response.output_audio_transcript.delta", "delta": w + " "}))
                await ws.send(json.dumps(self._done()))
                if self.transcript_after:
                    await asyncio.sleep(0.2)
                    await ws.send(json.dumps({"type": "conversation.item.input_audio_transcription.completed",
                                              "transcript": self.transcript}))

    def _done(self) -> dict:
        return {"type": "response.done", **({"response": {"usage": self.usage}} if self.usage else {})}

    def close(self):
        self.server.close()
        self.loop.call_soon_threadsafe(self.loop.stop)


@pytest.fixture
def realtime_server():
    servers = []

    def make(**kw):
        s = MockRealtime(**kw)
        servers.append(s)
        return s
    yield make
    for s in servers:
        s.close()


def tone(secs=2.0, sr=8000, f=440.0, amp=8000) -> np.ndarray:
    return (np.sin(np.arange(int(secs * sr)) * 2 * np.pi * f / sr) * amp).astype(np.int16)
