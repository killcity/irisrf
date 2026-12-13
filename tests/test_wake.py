"""The wake scan: 80 ms steps, peak scan past the crossing, first and last windows."""

from __future__ import annotations

import importlib.util

import numpy as np
import pytest

from irisrf.wake import STEP, WakeDetector


class FakeModel:
    """Scores 0.9 for the 80 ms frames in [hit_from, hit_to) (seconds of 16 kHz audio fed since reset)."""

    def __init__(self, hit_from=None, hit_to=None, peak=0.95, on_scan=None):
        self.hit_from, self.hit_to, self.peak, self.on_scan = hit_from, hit_to, peak, on_scan
        self.scans = 0
        self.sizes: list[int] = []
        self.fed = 0

    def reset(self):
        self.fed = 0
        self.scans += 1

    def predict(self, chunk):
        self.sizes.append(len(chunk))
        self.fed += len(chunk)
        t = self.fed / 16000
        s = 0.0
        if self.on_scan not in (None, self.scans):
            return {"m": 0.0}
        if self.hit_from is not None and self.hit_from <= t < self.hit_to:
            s = 0.6 if t < self.hit_from + 0.2 else self.peak
        return {"m": s}


def det(model, window_s=12.0):
    d = WakeDetector("unused.onnx", threshold=0.5, window_s=window_s)
    d._model = model
    return d


def test_steps_are_80ms_and_peak_is_scanned():
    m = FakeModel(hit_from=1.0, hit_to=2.0)
    t, best = det(m).find(np.zeros(8000 * 4, np.int16), 8000)
    assert set(m.sizes) == {STEP} and STEP == 1280
    assert t == pytest.approx(1.0, abs=0.09)
    assert best == 0.95                  # the peak came after the first crossing (0.6)


def test_no_wake_word_returns_best_score():
    t, best = det(FakeModel()).find(np.zeros(8000 * 3, np.int16), 8000)
    assert t is None and best == 0.0


def test_last_window_of_long_transmission():
    m = FakeModel(hit_from=3.0, hit_to=4.0, on_scan=2)   # 3 s into the LAST 5 s window
    t, _ = det(m, window_s=5.0).find(np.zeros(8000 * 20, np.int16), 8000)
    assert t == pytest.approx(15.0 + 3.0, abs=0.1)


@pytest.mark.skipif(importlib.util.find_spec("openwakeword") is None, reason="openwakeword not installed")
def test_openwakeword_imports_without_training_deps():
    from irisrf.wake import _install_stub
    _install_stub()
    from openwakeword.model import Model  # noqa: F401


def test_feature_models_download_is_checksum_pinned(tmp_path, http):
    from irisrf import wake
    http.routes[("GET", "/melspectrogram.onnx")] = lambda b, h: (200, "application/octet-stream", b"tampered")
    with pytest.raises(RuntimeError, match="checksum"):
        wake.ensure_feature_models(str(tmp_path), url=http.url + "/{name}", log=lambda *a: None)
    assert not (tmp_path / "melspectrogram.onnx").exists()
