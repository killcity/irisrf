"""End-to-end smoke test of the pipeline backend with local models only:
Piper speaks a question -> faster-whisper transcribes it -> a mock OpenAI-compatible LLM answers -> Piper speaks.

Skipped unless both are installed and a Piper voice is given:
    pip install faster-whisper piper-tts
    python -m piper.download_voices en_US-libritts_r-medium
    IRISRF_SMOKE_PIPER_MODEL=$PWD/en_US-libritts_r-medium.onnx pytest tests/test_smoke_local.py
(faster-whisper downloads the "tiny.en" model on first use.)
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil

import pytest

from irisrf.audio import RATE
from irisrf.backends.base import AskContext
from irisrf.backends.llm import OpenAICompatLLM
from irisrf.backends.pipeline import PipelineBackend
from irisrf.backends.stt import FasterWhisperSTT
from irisrf.backends.tts import PiperTTS
from irisrf.safety import called_regex

MODEL = os.environ.get("IRISRF_SMOKE_PIPER_MODEL", "")
pytestmark = pytest.mark.skipif(
    not MODEL or importlib.util.find_spec("faster_whisper") is None or shutil.which("piper") is None,
    reason="local smoke test: set IRISRF_SMOKE_PIPER_MODEL and install faster-whisper + piper-tts")


def test_local_pipeline_end_to_end(http):
    def chat(body, headers):
        q = json.loads(body)["messages"][-1]["content"]
        return 200, "application/json", {"choices": [{"message": {"content": f"You asked: {q}. The answer is Paris."}}]}
    http.routes[("POST", "/v1/chat/completions")] = chat
    tts = PiperTTS({"v": MODEL})
    question = tts.speak("Hey Iris, what is the capital of France?", "v")
    called = called_regex(["iris", "irus", "irys", "iras", "irish"])
    backend = PipelineBackend(FasterWhisperSTT("tiny.en", device="cpu"), OpenAICompatLLM(http.url + "/v1", "mock"),
                              tts, "v")
    ans = backend.ask(question, AskContext(instructions="be brief", called=lambda s: bool(called.search(s))))
    assert "france" in ans.heard.lower()
    assert called.search(ans.heard), ans.heard
    assert "Paris" in ans.text
    assert len(ans.audio) > RATE    # more than a second of speech
