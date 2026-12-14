"""On-device wake-word check with openWakeWord (ONNX runtime only).

Nothing leaves the station unless this check (or the transcript rescue, see tracker.py) finds the wake phrase.

Hard-won rules, keep them:
* Feed the model exactly 80 ms (1280 samples at 16 kHz) per predict() call. openWakeWord scores only the newest
  80 ms frame of each call, so bigger steps skip frames and miss the wake word entirely.
* After the first score over the threshold, keep scanning ~0.5 s (6 steps): the peak comes a little later, and the
  peak score is what gets logged and charted for threshold tuning.
* Long transmissions: check the first AND the last ``window_s`` seconds. People often give a callsign or talk first
  and call the assistant at the end.
* ncpu=2 on a Raspberry Pi 4 is about 3x faster than 1 (a 12 s window takes ~0.5 s).

Several models (e.g. the old and the new name during a rename) run side by side, each with its own threshold. Their
scores are scaled so that a model at its own threshold scores exactly ``base_threshold``: the logged 0-1 score and
the single sensitivity slider (``threshold``) keep their meaning for all of them.
"""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import os
import sys
import threading
import types

import numpy as np

from .audio import resample

STEP = 1280          # 80 ms at 16 kHz: REQUIRED, see above

# openWakeWord's shared feature models (melspectrogram, Google speech-embedding backbone), fetched on first use
# instead of being shipped: see docs/LICENSE-AUDIT.md. Pinned by SHA-256.
FEATURE_MODELS = {
    "melspectrogram.onnx": "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
    "embedding_model.onnx": "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f",
}
FEATURE_URL = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/{name}"


def ensure_feature_models(directory: str, url: str = FEATURE_URL, log=print) -> tuple[str, str]:
    """(melspectrogram path, embedding path) in ``directory``, downloading and checking them if missing."""
    import hashlib
    import urllib.request
    os.makedirs(directory, exist_ok=True)
    paths = []
    for name, sha in FEATURE_MODELS.items():
        p = os.path.join(directory, name)
        if not os.path.exists(p):
            log(f"downloading openWakeWord feature model {name}")
            with urllib.request.urlopen(url.format(name=name), timeout=60) as r:
                data = r.read()
            if hashlib.sha256(data).hexdigest() != sha:
                raise RuntimeError(f"{name}: checksum mismatch, not used")
            with open(p + ".tmp", "wb") as f:
                f.write(data)
            os.replace(p + ".tmp", p)
        paths.append(p)
    return paths[0], paths[1]
PEAK_STEPS = 6       # ~0.5 s past the first crossing


class _StubTrainingDeps(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """openwakeword imports scikit-learn and scipy only for training and custom verifiers, which we don't use.
    Serve empty modules for them so the runtime image stays small (they are ~100 MB)."""

    def __init__(self, names: set[str]):
        self.names = names

    def find_spec(self, name, path, target=None):
        if name.split(".")[0] in self.names:
            return importlib.machinery.ModuleSpec(name, self, is_package=True)
        return None

    def create_module(self, spec):
        m = types.ModuleType(spec.name)
        m.__path__ = []
        m.__getattr__ = lambda attr: object
        return m

    def exec_module(self, module):
        pass


def _install_stub() -> None:
    import importlib.util
    missing = {m for m in ("sklearn", "scipy") if importlib.util.find_spec(m) is None}  # real ones are used
    if missing and not any(isinstance(f, _StubTrainingDeps) for f in sys.meta_path):
        sys.meta_path.insert(0, _StubTrainingDeps(missing))


def _key(path: str) -> str:
    """openWakeWord names each model's score by its file name without the extension."""
    return os.path.splitext(os.path.basename(path))[0]


class WakeDetector:
    def __init__(self, model_path: str | list[str], threshold: float = 0.5, window_s: float = 12.0, ncpu: int = 2,
                 melspec_model: str = "", embedding_model: str = "", thresholds: list[float] | None = None):
        self.model_paths = [model_path] if isinstance(model_path, str) else list(model_path)
        self.model_path = self.model_paths[0] if self.model_paths else ""
        self.threshold, self.base_threshold, self.window_s = threshold, threshold, window_s
        own = list(thresholds or [])
        self.own = {_key(p): (float(own[i]) if i < len(own) else threshold) for i, p in enumerate(self.model_paths)}
        self.ncpu, self.melspec_model, self.embedding_model = ncpu, melspec_model, embedding_model
        self._model = None
        self._lock = threading.Lock()

    def score(self, scores: dict) -> float:
        """The best model's score, scaled to the common threshold."""
        return max((float(v) * self.base_threshold / self.own.get(k, self.base_threshold) for k, v in scores.items()),
                   default=0.0)

    def _load(self):
        _install_stub()
        from openwakeword.model import Model
        kw = {}
        if self.melspec_model and self.embedding_model:
            kw = {"melspec_model_path": self.melspec_model, "embedding_model_path": self.embedding_model}
        for p in self.model_paths:
            if not os.path.exists(p):
                raise FileNotFoundError(f"wake word model not found: {p}")
        self._model = Model(wakeword_models=self.model_paths, inference_framework="onnx", ncpu=self.ncpu, **kw)

    def find(self, x: np.ndarray, sr: int) -> tuple[float | None, float]:
        """(seconds into x where the wake phrase ends or None, best score)."""
        with self._lock:
            n = int(self.window_s * sr)
            if len(x) <= 2 * n:
                return self._scan(x, sr, 0.0)
            a = self._scan(x[:n], sr, 0.0)
            if a[0] is not None:
                return a
            b = self._scan(x[-n:], sr, (len(x) - n) / sr)
            return b if b[0] is not None else (None, max(a[1], b[1]))

    def _scan(self, x: np.ndarray, sr: int, offset: float) -> tuple[float | None, float]:
        if self._model is None:
            self._load()
        self._model.reset()
        x = resample(x, sr, 16000)
        best, hit = 0.0, None
        for i in range(0, len(x) - STEP, STEP):
            s = self.score(self._model.predict(x[i:i + STEP]))
            best = max(best, s)
            if hit is None and s >= self.threshold:
                hit = i
            if hit is not None and i - hit >= PEAK_STEPS * STEP:
                break
        return ((hit + STEP) / 16000 + offset if hit is not None else None), best
