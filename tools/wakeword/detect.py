#!/usr/bin/env python3
"""Run an openWakeWord model over a WAV file and print detections.

usage: detect.py FILE.wav --model my_phrase.onnx [--threshold 0.5] [--scores]

Any sample rate / channel count is accepted (mixed to mono, resampled to 16 kHz).
Runtime deps: openwakeword (installed with --no-deps), onnxruntime, numpy, tqdm, requests;
scipy and soundfile are optional.  The shared feature models melspectrogram.onnx and
embedding_model.onnx are used from this script's directory if present, else from the
openwakeword package (openwakeword.utils.download_models()).
"""
import argparse
import os
import sys
import wave

import numpy as np

try:
    from scipy.signal import resample_poly
except ImportError:  # numpy-only fallback (windowed-sinc polyphase), keeps scipy optional on the Pi
    def resample_poly(x, up, down, taps_per_phase=32):
        L = taps_per_phase * max(up, down)
        n = np.arange(-L, L + 1)
        fc = 0.5 / max(up, down)
        h = 2 * fc * np.sinc(2 * fc * n) * np.kaiser(len(n), 8.0) * up
        y = np.zeros(len(x) * up)
        y[::up] = x
        y = np.convolve(y, h)[L:L + len(x) * up]
        return y[::down]

HERE = os.path.dirname(os.path.abspath(__file__))


def read_wav(path):
    try:
        import soundfile as sf
        x, sr = sf.read(path, dtype="float32", always_2d=True)
        x = x.mean(axis=1)
    except ImportError:  # stdlib fallback (16-bit / 8-bit / 32-bit PCM)
        with wave.open(path, "rb") as w:
            sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
            raw = w.readframes(w.getnframes())
        dt = {1: np.uint8, 2: np.int16, 4: np.int32}[sw]
        x = np.frombuffer(raw, dtype=dt).astype(np.float32)
        x = (x - 128) / 128 if sw == 1 else x / float(2 ** (8 * sw - 1))
        x = x.reshape(-1, ch).mean(axis=1)
    if sr != 16000:
        g = np.gcd(int(sr), 16000)
        x = resample_poly(x, 16000 // g, int(sr) // g)
    return (np.clip(x, -1, 1) * 32767).astype(np.int16)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("--model", required=True)
    ap.add_argument("--threshold", type=float, default=0.995)
    ap.add_argument("--refractory", type=float, default=1.5, help="seconds to ignore after a detection")
    ap.add_argument("--scores", action="store_true", help="print every frame's score")
    a = ap.parse_args()

    try:
        import sklearn  # noqa: F401  (openwakeword/__init__ imports it for the optional custom verifier)
    except ImportError:  # not needed for inference: stub it so the Pi doesn't need scikit-learn
        import types
        for mod in ("sklearn", "sklearn.linear_model", "sklearn.pipeline", "sklearn.preprocessing"):
            sys.modules[mod] = types.ModuleType(mod)
        sys.modules["sklearn.linear_model"].LogisticRegression = None
        sys.modules["sklearn.pipeline"].make_pipeline = None
        sys.modules["sklearn.preprocessing"].FunctionTransformer = None
        sys.modules["sklearn.preprocessing"].StandardScaler = None
    from openwakeword.model import Model
    kw = {}
    if os.path.exists(os.path.join(HERE, "melspectrogram.onnx")):
        kw = dict(melspec_model_path=os.path.join(HERE, "melspectrogram.onnx"),
                  embedding_model_path=os.path.join(HERE, "embedding_model.onnx"))
    m = Model(wakeword_models=[a.model], inference_framework="onnx", **kw)
    name = list(m.models.keys())[0]

    audio = read_wav(a.wav)
    audio = np.concatenate([audio, np.zeros(16000, dtype=np.int16)])  # flush the last phrase
    chunk = 1280  # 80 ms
    last_hit, n_hits, peak = -1e9, 0, 0.0
    for i in range(0, len(audio) - chunk + 1, chunk):
        s = float(m.predict(audio[i:i + chunk])[name])
        t = (i + chunk) / 16000
        peak = max(peak, s)
        if a.scores:
            print(f"{t:8.2f}s  {s:.3f}")
        if s >= a.threshold and t - last_hit > a.refractory:
            last_hit = t
            n_hits += 1
            print(f"DETECT {name} at {t:7.2f}s  score {s:.3f}")
    print(f"{n_hits} detection(s); max score {peak:.3f}; threshold {a.threshold}; audio {len(audio)/16000 - 1:.1f}s",
          file=sys.stderr)


if __name__ == "__main__":
    main()
