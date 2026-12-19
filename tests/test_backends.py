"""Backends against mock servers (no keys, no network)."""

from __future__ import annotations

import json
import threading
import time

import numpy as np
import pytest
from conftest import tone

from irisrf import callsign
from irisrf.audio import read_wav, wav_bytes
from irisrf.backends.base import AskContext
from irisrf.backends.llm import AnthropicLLM, OpenAICompatLLM
from irisrf.backends.pipeline import PipelineBackend
from irisrf.backends.realtime import OpenAIRealtime, XaiRealtime
from irisrf.backends.stt import OpenAISTT, XaiSTT
from irisrf.backends.tts import OpenAITTS, PiperTTS, XaiTTS
from irisrf.safety import called_regex

CALLED = called_regex(["iris"])
# an invented record served by the mock server (the callsign is only a well-formed placeholder)
CALLOOK = {"status": "VALID", "type": "PERSON", "name": "EXAMPLE, PAT Q", "current": {"operClass": "EXTRA"},
           "address": {"line1": "123 SECRET ST", "line2": "ANYTOWN, ST 00000", "attn": ""},
           "location": {"latitude": "1.0", "longitude": "2.0", "gridsquare": "AA00aa"},
           "otherInfo": {"expiryDate": "01/01/2034", "ulsUrl": "x"}}


def ctx(**kw):
    return AskContext(instructions="be brief", called=lambda s: bool(CALLED.search(s or "")), **kw)


class FakeSpeaker:
    def speak(self, text, voice):
        return np.zeros(800, np.int16)

    def voices(self):
        return [{"id": "v1", "name": "V1", "gender": ""}]


def callook_route(http):
    http.routes[("GET", "/K0ZZZ/json")] = lambda b, h: (200, "application/json", CALLOOK)
    return http.url + "/{call}/json"


# ---------------------------------------------------------------- realtime
def test_xai_realtime_answer(realtime_server):
    srv = realtime_server()
    b = XaiRealtime(srv.url, "test-key", "ara", FakeSpeaker(), web_search=True)
    heard_cb = threading.Event()
    ans = b.ask(tone(2.0), ctx(on_heard=heard_cb.set))
    assert ans.heard == "hey iris what is ohms law"
    assert ans.text == "Voltage equals current times resistance."
    assert len(ans.audio) == 8000               # 1 s at 8 kHz, no resampling
    assert heard_cb.wait(2)
    assert len(srv.received_audio) == 2 * 16000  # all of the question, 8 kHz int16
    s = srv.sessions[0]
    assert s["voice"] == "ara" and s["turn_detection"] == {"type": None}
    assert {"type": "web_search"} in s["tools"] and any(t.get("name") == "lookup_callsign" for t in s["tools"])
    assert srv.headers[0]["authorization"] == "Bearer test-key"
    b.close()


def test_realtime_reconfigures_for_context(realtime_server):
    srv = realtime_server()
    b = XaiRealtime(srv.url, "k", "ara", FakeSpeaker())
    b.base_instructions = "base"
    b.ask(tone(1.0), AskContext(instructions="base plus history"))
    assert [s["instructions"] for s in srv.sessions] == ["base", "base plus history"]
    b.close()


def test_realtime_no_words_returns_quickly(realtime_server):
    srv = realtime_server(transcript="")
    b = XaiRealtime(srv.url, "k", "ara", FakeSpeaker())
    t0 = time.time()
    ans = b.ask(tone(1.0), ctx())
    assert ans.heard == "" and len(ans.audio) == 0 and time.time() - t0 < 5
    b.close()


def test_realtime_no_reply_is_nothing_to_answer(realtime_server, monkeypatch):
    from irisrf.backends import realtime
    monkeypatch.setattr(realtime, "START_TIMEOUT_S", 0.5)
    srv = realtime_server(silent=True)
    b = XaiRealtime(srv.url, "k", "ara", FakeSpeaker())
    ans = b.ask(tone(1.0), ctx())          # a kerchunk: no reply ever comes; not an error
    assert ans.heard == "" and len(ans.audio) == 0
    b.close()


def test_realtime_callsign_tool(realtime_server, http):
    url = callook_route(http)
    srv = realtime_server(tool_call=json.dumps({"callsign": "k0zzz"}), transcript="hey iris who is K0ZZZ")
    b = XaiRealtime(srv.url, "k", "ara", FakeSpeaker(), callook_url=url)
    ans = b.ask(tone(1.0), ctx())
    assert ans.text
    out = json.loads(srv.tool_outputs[0]["output"])
    assert out["name"] == "Pat Q Example" and out["town"] == "Anytown" and out["license_class"] == "Amateur Extra"
    assert "SECRET" not in json.dumps(out) and "AA00aa" not in json.dumps(out)
    b.close()


def test_realtime_does_not_look_up_the_callers_own_id(realtime_server, http):
    url = callook_route(http)
    srv = realtime_server(tool_call=json.dumps({"callsign": "k0zzz"}),
                          transcript="K 0 Z Z Z. hey iris when do the patriots play next")
    b = XaiRealtime(srv.url, "k", "ara", FakeSpeaker(), callook_url=url)
    b.ask(tone(1.0), ctx())
    assert "skipped" in json.loads(srv.tool_outputs[0]["output"])
    b.close()


def test_openai_realtime_resamples_and_waits_for_late_transcript(realtime_server):
    srv = realtime_server(answer_rate=24000, transcript_after=True)
    b = OpenAIRealtime(srv.url, "k", "marin", FakeSpeaker(), model="gpt-realtime")
    ans = b.ask(tone(1.0), ctx())
    assert ans.heard == "hey iris what is ohms law"        # arrived after response.done
    assert abs(len(ans.audio) - 8000) <= 2                    # 24 kHz -> 8 kHz
    assert len(srv.received_audio) == 2 * 24000              # 8 kHz -> 24 kHz going in
    s = srv.sessions[0]
    assert s["type"] == "realtime" and s["audio"]["output"]["voice"] == "marin"
    assert s["audio"]["input"]["transcription"]["model"]
    b.close()


def test_realtime_slow_callback(realtime_server):
    srv = realtime_server()
    b = XaiRealtime(srv.url, "k", "ara", FakeSpeaker())
    slow = threading.Event()
    b.ask(tone(1.0), ctx(on_slow=slow.set, slow_s=0.0))
    assert slow.wait(2)
    b.close()


# ---------------------------------------------------------------- speech to text / text to speech
def test_xai_stt_and_tts(http):
    http.routes[("POST", "/v1/stt")] = lambda b, h: (200, "application/json", {"text": "hey iris"})
    http.routes[("POST", "/v1/tts")] = lambda b, h: (200, "audio/wav", wav_bytes(tone(0.5, 8000)))
    http.routes[("GET", "/v1/tts/voices")] = lambda b, h: (200, "application/json",
                                                           {"voices": [{"voice_id": "ara", "name": "Ara"}]})
    assert XaiSTT("k", http.url + "/v1").transcribe(wav_bytes(tone(1.0))) == "hey iris"
    _, _, headers, body = http.requests[-1]
    assert b'name="language"' in body and headers["Authorization"] == "Bearer k"
    tts = XaiTTS("k", http.url + "/v1")
    assert len(tts.speak("hello", "ara")) == 4000
    assert http.json_bodies("/v1/tts")[0]["language"] == "en"
    assert tts.voices()[0]["id"] == "ara"


def test_openai_stt_and_tts_resample(http):
    http.routes[("POST", "/v1/audio/transcriptions")] = lambda b, h: (200, "application/json", {"text": "ok"})
    http.routes[("POST", "/v1/audio/speech")] = lambda b, h: (200, "audio/wav", wav_bytes(tone(1.0, 24000), 24000))
    assert OpenAISTT("k", http.url + "/v1", "whisper-1").transcribe(wav_bytes(tone(1.0))) == "ok"
    x = OpenAITTS("k", http.url + "/v1").speak("hi", "marin")
    assert abs(len(x) - 8000) <= 2
    assert http.json_bodies("/v1/audio/speech")[0]["response_format"] == "wav"


def test_piper_runs_as_a_program(tmp_path):
    fake = tmp_path / "piper"
    fake.write_text("#!/usr/bin/env python3\n"
                    "import sys, wave\nargs = sys.argv\nout = args[args.index('--output_file') + 1]\n"
                    "text = sys.stdin.read()\nw = wave.open(out, 'wb'); w.setnchannels(1); w.setsampwidth(2)\n"
                    "w.setframerate(16000); w.writeframes(b'\\x00\\x01' * 16000 * len(text.split())); w.close()\n")
    fake.chmod(0o755)
    tts = PiperTTS({"amy": "/models/amy.onnx"}, command=str(fake))
    assert len(tts.speak("one two", "amy")) == 16000          # 2 s at 16 kHz -> 8 kHz
    assert tts.voices() == [{"id": "amy", "name": "amy", "gender": ""}]


# ---------------------------------------------------------------- language models
def test_openai_compat_llm_tool_loop(http):
    url = callook_route(http)
    calls = []

    def chat(body, headers):
        req = json.loads(body)
        calls.append(req)
        if len(calls) == 1:
            return 200, "application/json", {"choices": [{"message": {"role": "assistant", "content": None,
                                                                      "tool_calls": [{"id": "c1", "type": "function",
                                                                                      "function": {"name": "lookup_callsign",
                                                                                                   "arguments": "{\"callsign\": \"K0ZZZ\"}"}}]}}]}
        return 200, "application/json", {"choices": [{"message": {"role": "assistant", "content": "That's Pat."}}]}
    http.routes[("POST", "/v1/chat/completions")] = chat
    llm = OpenAICompatLLM(http.url + "/v1", "some-model", key="", callook_url=url)
    assert llm.chat("sys", "who is K0ZZZ") == "That's Pat."
    assert calls[0]["messages"][0] == {"role": "system", "content": "sys"}
    assert calls[0]["tools"][0]["function"]["name"] == "lookup_callsign"
    tool_msg = calls[1]["messages"][-1]
    assert tool_msg["role"] == "tool" and json.loads(tool_msg["content"])["name"] == "Pat Q Example"
    assert "Authorization" not in http.requests[-1][2]        # no key configured (e.g. Ollama)


def test_anthropic_llm_tool_loop(http):
    url = callook_route(http)
    calls = []

    def messages(body, headers):
        req = json.loads(body)
        calls.append((req, {k.lower(): v for k, v in headers.items()}))
        if len(calls) == 1:
            return 200, "application/json", {"stop_reason": "tool_use", "content": [
                {"type": "text", "text": "Let me check."},
                {"type": "tool_use", "id": "tu1", "name": "lookup_callsign", "input": {"callsign": "K0ZZZ"}}]}
        return 200, "application/json", {"stop_reason": "end_turn", "content": [{"type": "text", "text": "Pat Example."}]}
    http.routes[("POST", "/v1/messages")] = messages
    llm = AnthropicLLM("secret", "some-model", base_url=http.url, callook_url=url)
    assert llm.chat("sys", "who is K0ZZZ") == "Pat Example."
    req, headers = calls[0]
    assert req["system"] == "sys" and req["tools"][0]["name"] == "lookup_callsign"
    assert headers["x-api-key"] == "secret" and headers["anthropic-version"]
    second = calls[1][0]["messages"]
    assert second[1]["role"] == "assistant" and second[1]["content"][1]["type"] == "tool_use"
    res = second[2]["content"][0]
    assert res["type"] == "tool_result" and res["tool_use_id"] == "tu1"


def test_anthropic_refusal_gives_no_answer(http):
    http.routes[("POST", "/v1/messages")] = lambda b, h: (200, "application/json",
                                                          {"stop_reason": "refusal", "content": []})
    assert AnthropicLLM("k", "m", base_url=http.url).chat("s", "q") == ""


# ---------------------------------------------------------------- pipeline
class FakeSTT:
    def __init__(self, text):
        self.text = text

    def transcribe(self, wav):
        read_wav(wav)
        return self.text


class FakeLLM:
    def __init__(self, text="Fine, thanks.", delay=0.0):
        self.text, self.delay, self.calls = text, delay, 0

    def chat(self, instructions, question):
        self.calls += 1
        time.sleep(self.delay)
        return self.text


def test_pipeline_answers_when_named():
    llm = FakeLLM()
    heard = threading.Event()
    b = PipelineBackend(FakeSTT("hey iris how are you"), llm, FakeSpeaker(), "v1")
    ans = b.ask(tone(1.0), ctx(on_heard=heard.set))
    assert (ans.heard, ans.text, len(ans.audio)) == ("hey iris how are you", "Fine, thanks.", 800)
    assert heard.wait(1) and llm.calls == 1


def test_pipeline_skips_model_without_name():
    llm = FakeLLM()
    ans = PipelineBackend(FakeSTT("nice weather today"), llm, FakeSpeaker()).ask(tone(1.0), ctx())
    assert ans.heard == "nice weather today" and ans.text == "" and llm.calls == 0


def test_pipeline_slow_and_accept_text():
    slow = threading.Event()
    b = PipelineBackend(FakeSTT("hey iris, weather?"), FakeLLM("SKIP", delay=0.3), FakeSpeaker())
    ans = b.ask(tone(1.0), ctx(on_slow=slow.set, slow_s=0.05, accept_text=lambda t: t != "SKIP"))
    assert slow.is_set() and ans.text == "SKIP" and len(ans.audio) == 0


def test_callsign_tool_rejects_non_us():
    assert callsign.lookup_callsign("G4ABC") == {"error": "not a US amateur callsign"}
    assert callsign.run_tool("not json")["error"].startswith("lookup failed")


def test_realtime_no_reply_to_a_real_question_is_asked_again(realtime_server, monkeypatch):
    """12-14 20:51: a 3.9 s follow-up got nothing back at all. Asked again on a new connection, it's answered."""
    from irisrf.backends import realtime
    monkeypatch.setattr(realtime, "START_TIMEOUT_S", 0.5)
    srv = realtime_server(silent=True)
    logged = []
    b = XaiRealtime(srv.url, "k", "ara", FakeSpeaker(), log=lambda *a: logged.append(" ".join(map(str, a))))
    conns = []
    real_connect = b._connect

    async def connect():
        conns.append(1)
        if len(conns) == 2:
            srv.silent = False          # the second connection works
        return await real_connect()
    b._connect = connect
    ans = b.ask(tone(2.0), ctx())
    assert ans.heard == "hey iris what is ohms law" and len(ans.audio) and len(conns) == 2
    assert any("asking again" in m for m in logged)
    srv.silent = True
    conns.clear()
    assert b.ask(tone(1.0), ctx()).heard == "" and len(conns) == 1    # a 1 s kerchunk: not asked again
    b.close()


def test_follow_up_chirps_only_once_it_is_answering(realtime_server):
    """A follow-up gets the chirp and bleeps when the reply starts with words, never for a SKIP."""
    srv = realtime_server(transcript="so business as usual huh", answer="Pretty much, yeah.")
    b = XaiRealtime(srv.url, "k", "ara", FakeSpeaker())
    answering = threading.Event()
    ans = b.ask(tone(2.0), AskContext(instructions="i", followup=True, on_answering=answering.set))
    assert ans.text == "Pretty much, yeah." and answering.wait(2)
    srv2 = realtime_server(transcript="hey Dana how's it going", answer="SKIP")
    b2 = XaiRealtime(srv2.url, "k", "ara", FakeSpeaker())
    quiet = threading.Event()
    assert b2.ask(tone(2.0), AskContext(instructions="i", followup=True, on_answering=quiet.set)).text == "SKIP"
    assert not quiet.wait(0.5)
    b.close()
    b2.close()


def test_a_slow_web_search_gets_more_time_and_is_not_restarted(realtime_server, monkeypatch):
    """12-15 18:24: a search ran past 20 s; it was asked again from scratch, timed out again, and went quiet."""
    from irisrf.backends import realtime
    monkeypatch.setattr(realtime, "TOTAL_TIMEOUT_S", 0.5)
    monkeypatch.setattr(realtime, "SEARCH_TIMEOUT_S", 3.0)
    srv = realtime_server()
    srv.search_s = 1.5                       # longer than the normal limit, inside the search limit
    b = XaiRealtime(srv.url, "k", "ara", FakeSpeaker())
    ans = b.ask(tone(2.0), ctx())
    assert ans.text == "Voltage equals current times resistance."
    monkeypatch.setattr(realtime, "SEARCH_TIMEOUT_S", 0.8)
    srv.search_s = 5.0                       # never finishes in time
    before = srv.connections
    slow = []
    with pytest.raises(realtime.SlowAnswer):
        b.ask(tone(2.0), AskContext(instructions="i", on_slow=lambda: slow.append(1), slow_s=0.1))
    assert srv.connections - before <= 1 and len(slow) == 1      # not asked again; "Checking on that" once
    b.close()


def test_follow_up_about_her_gets_no_chirp(realtime_server):
    """12-18 07:51: the model answered talk about her; for_it holds the chirp back whatever the model says."""
    srv = realtime_server(transcript="what did I call her? I thought I said Iris", answer="You did say Iris!")
    b = XaiRealtime(srv.url, "k", "ara", FakeSpeaker())
    quiet = threading.Event()
    ans = b.ask(tone(2.0), AskContext(instructions="i", followup=True, on_answering=quiet.set,
                                      for_it=lambda s: "said iris" not in s.lower()))
    assert ans.text == "You did say Iris!" and not quiet.wait(0.5)
    b.close()
