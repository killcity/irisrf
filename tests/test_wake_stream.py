"""The wake-word scan while a long transmission is still being received (wake_stream.py)."""

from __future__ import annotations

import os
import struct
import time

import numpy as np

from irisrf.wake_stream import WakeStream, _pcm_start


def wav_header(rate=8000):
    # a header as app_rpt leaves it while recording: sizes not filled in yet
    return (b"RIFF" + struct.pack("<I", 0) + b"WAVE" + b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
            + b"data" + struct.pack("<I", 0))


class LoudModel:
    """Fires on loud audio: stands in for openWakeWord."""
    def __init__(self):
        self.calls = 0

    def predict(self, chunk):
        self.calls += 1
        return {"m": 1.0 if np.abs(chunk).max() > 20000 else 0.0}

    def reset(self):
        pass


def key(t):
    return time.strftime("%Y%m%d%H%M%S", time.gmtime(t)) + f"{int(t * 100) % 100:02d}"


def test_finds_the_wake_word_in_the_middle_of_a_growing_recording(tmp_path):
    m = LoudModel()
    s = WakeStream(str(tmp_path), lambda: m, lambda sc: max(sc.values()), lambda: 0.5, skip_s=9.0)
    log = tmp_path / "20261214.txt"
    log.write_text("")
    s.step()                                    # first look: starts at the end of the log
    t0 = time.time() - 60
    k = key(t0)
    with open(log, "a") as f:
        f.write(f"{k},RXKEY,MAIN\n")
    wav = tmp_path / f"{k}.wav"
    with open(wav, "wb") as f:
        f.write(wav_header())
    quiet, loud = np.full(8000, 300, "<i2"), np.full(8000, 30000, "<i2")
    for sec in range(40):                       # one long keyup, written as it's received
        with open(wav, "ab") as f:
            f.write((loud if sec == 30 else quiet).tobytes())
        s.step()
    hit, best = s.result(k, 40.0, wait_s=0)
    assert hit is not None and 30.0 < hit <= 31.1 and best == 1.0
    assert m.calls < 40 * 12.5 - 8 * 12.5       # the first 9 s (the end scan's) were not scanned


def test_joined_receptions_count_as_one_and_short_ones_cost_nothing(tmp_path):
    m = LoudModel()
    s = WakeStream(str(tmp_path), lambda: m, lambda sc: max(sc.values()), lambda: 0.5, skip_s=9.0)
    log = tmp_path / "20261214.txt"
    log.write_text("")
    s.step()
    t = time.time() - 120
    lines, first = [], key(t)
    for i in range(4):                          # 4 keyups of 6 s, 0.5 s apart: one 24 s transmission
        k, end = key(t), key(t + 6)
        with open(tmp_path / f"{k}.wav", "wb") as f:
            f.write(wav_header() + (np.full(48000, 30000 if i == 3 else 300, "<i2")).tobytes())
        lines += [f"{k},RXKEY,MAIN\n", f"{end},RXUNKEY,MAIN\n"]
        t += 6.5
    with open(log, "a") as f:
        f.writelines(lines)
    s.step()
    hit, _ = s.result(first, 24.0, wait_s=0)
    assert hit is not None and 18.0 < hit <= 18.2
    # a short one alone: nothing to scan past the end scan's window
    m.calls = 0
    k, end = key(t + 30), key(t + 35)
    with open(tmp_path / f"{k}.wav", "wb") as f:
        f.write(wav_header() + np.full(40000, 30000, "<i2").tobytes())
    with open(log, "a") as f:
        f.write(f"{k},RXKEY,MAIN\n{end},RXUNKEY,MAIN\n")
    s.step()
    assert m.calls == 0 and s.result(k, 5.0, wait_s=0) == (None, 0.0)


def test_pcm_start_reads_a_growing_header(tmp_path):
    p = tmp_path / "x.wav"
    p.write_bytes(wav_header(8000))
    assert _pcm_start(str(p)) == (44, 8000)
    p.write_bytes(b"nope")
    assert _pcm_start(str(p)) is None
    assert _pcm_start(os.path.join(str(tmp_path), "missing.wav")) is None
