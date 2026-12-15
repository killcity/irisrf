"""Wake-word scanning while a long transmission is still being received.

At the end of a transmission the engine scans only its first and last ``wake.window_s`` seconds: on a Pi a full scan
takes about as long as the audio, so a two-minute over would be answered a minute or two late. A "Hey Iris" in the
middle of a long over was never heard (12-14 19:38, 87 s into 94 s).

This thread follows the node's key log and the recordings as app_rpt writes them (also a file still growing during
one long keyup), and feeds the wake model in real time, starting a little before the end of the first window (the
end-of-transmission scan has the start covered). Short transmissions cost nothing. When the transmission ends, the
engine asks ``result(first key)`` for a hit the end scans couldn't see.
"""

from __future__ import annotations

import glob
import os
import struct
import threading
import time
from collections import OrderedDict
from collections.abc import Callable

import numpy as np

from .archive import key_time, wav_for
from .audio import resample
from .wake import STEP

LEAD_S = 3.0    # start this much before the end of the first window: the model needs a moment of context


def _pcm_start(path: str) -> tuple[int, int] | None:
    """(byte offset of the samples, sample rate) of a 16-bit mono WAV, read from its header even while it grows."""
    try:
        with open(path, "rb") as f:
            head = f.read(512)
    except OSError:
        return None
    if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
        return None
    i, rate = 12, 0
    while i + 8 <= len(head):
        cid, size = head[i:i + 4], struct.unpack("<I", head[i + 4:i + 8])[0]
        if cid == b"fmt ":
            fmt, ch, rate = struct.unpack("<HHI", head[i + 8:i + 16])
            bits = struct.unpack("<H", head[i + 22:i + 24])[0]
            if fmt != 1 or ch != 1 or bits != 16:
                return None
        elif cid == b"data":
            return (i + 8, rate) if rate else None
        i += 8 + size + (size & 1)
    return None


class WakeStream:
    def __init__(self, archive_dir: str, model: Callable[[], object], score: Callable[[dict], float],
                 threshold: Callable[[], float], skip_s: float, merge_gap: float = 0.8,
                 log: Callable[..., None] | None = None, poll_s: float = 0.5):
        self.dir, self.make_model, self.score, self.threshold = archive_dir, model, score, threshold
        self.skip_s, self.merge_gap, self.poll_s = max(0.0, skip_s), merge_gap, poll_s
        self.log = log or (lambda *a: None)
        self._model = None
        self._lock = threading.Condition()
        self._results: OrderedDict[str, dict] = OrderedDict()   # first key -> {hit, best, covered, done}
        self._log_pos: dict[str, int] = {}
        self._group: dict | None = None
        self._stop = threading.Event()

    # ---------------------------------------------------------------- the engine's side
    def result(self, key: str, dur: float, wait_s: float = 8.0) -> tuple[float | None, float]:
        """(seconds into the transmission where the wake phrase ends, or None; best score), waiting up to wait_s for
        the scan to reach the end. Seconds count over the joined receptions, as the engine joins them."""
        end = time.time() + wait_s
        with self._lock:
            while True:
                r = self._results.get(key)
                if r is not None and (r["hit"] is not None or r["covered"] >= dur - 0.5):
                    return r["hit"], r["best"]
                left = end - time.time()
                if left <= 0:
                    return (r["hit"], r["best"]) if r else (None, 0.0)
                self._lock.wait(min(left, 0.25))

    def start(self) -> None:
        threading.Thread(target=self._run, name="wake-stream", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    # ---------------------------------------------------------------- the scanning thread
    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.step()
            except Exception as e:
                self.log("wake scan while receiving failed:", repr(e)[:120])
                self._group = None
            self._stop.wait(self.poll_s)

    def _events(self) -> list[tuple[str, str]]:
        """New RXKEY / RXUNKEY lines from the node's key log since the last call. Logs that existed at the first call
        are read from their end (nothing old is scanned); a log that appears later (a new day) from its start."""
        out, first = [], not self._log_pos
        for logf in sorted(glob.glob(os.path.join(self.dir, "*.txt")))[-2:]:
            try:
                with open(logf, "rb") as f:
                    if logf not in self._log_pos and first:
                        self._log_pos[logf] = f.seek(0, os.SEEK_END)
                        continue
                    pos = self._log_pos.get(logf, 0)
                    f.seek(pos)
                    data = f.read()
            except OSError:
                continue
            end = data.rfind(b"\n") + 1          # a half-written last line is read next time
            self._log_pos[logf] = pos + end
            for line in data[:end].decode(errors="replace").splitlines():
                fields = line.strip().split(",")
                if len(fields) >= 2 and fields[1] in ("RXKEY", "RXUNKEY"):
                    out.append((fields[0], fields[1]))
        return out

    def step(self) -> None:
        for k, ev in self._events():
            g = self._group
            if ev == "RXKEY":
                if g is None or g["unkey"] is None or key_time(k) - key_time(g["unkey"]) > self.merge_gap:
                    self._new_group(k)
                self._group["pieces"].append({"key": k, "pos": None, "rate": 0, "done": False})
                self._group["unkey"] = None
            elif g is not None:
                g["unkey"] = k
                if g["pieces"]:
                    g["pieces"][-1]["done"] = True
        if self._group is not None:
            self._feed(self._group)

    def _new_group(self, key: str) -> None:
        self._group = {"key": key, "pieces": [], "unkey": None, "t": 0.0, "buf": np.zeros(0, np.float32),
                       "fed16": 0, "skip16": int(self.skip_s * 16000)}
        if self._model is not None and hasattr(self._model, "reset"):
            self._model.reset()
        with self._lock:
            self._results[key] = {"hit": None, "best": 0.0, "covered": 0.0}
            while len(self._results) > 30:
                self._results.popitem(last=False)
            self._lock.notify_all()

    def _feed(self, g: dict) -> None:
        r = self._results.get(g["key"])
        if r is None:
            return
        for p in g["pieces"]:
            path = p.get("path") or wav_for(self.dir, p["key"])
            if path is None:
                return                            # not written yet: next time (keeps the pieces in order)
            p["path"] = path
            if p["pos"] is None:
                st = _pcm_start(path)
                if st is None:
                    return                        # not written yet: next time (keeps the pieces in order)
                p["pos"], p["rate"] = st
            try:
                with open(path, "rb") as f:
                    f.seek(p["pos"])
                    raw = f.read()
            except OSError:
                return
            raw = raw[:len(raw) - len(raw) % 2]
            if p["done"] and not raw and p.get("drained"):
                continue
            if raw:
                p["pos"] += len(raw)
                x = np.frombuffer(raw, "<i2")
                g["t"] += len(x) / p["rate"]
                if r["hit"] is None:
                    self._predict(g, r, resample(x, p["rate"], 16000))
            if p["done"]:
                p["drained"] = True
        with self._lock:
            r["covered"] = g["t"]
            self._lock.notify_all()

    def _predict(self, g: dict, r: dict, y: np.ndarray) -> None:
        start = g["fed16"] + len(g["buf"])
        skip = g["skip16"] - start                # still inside the part the end scan covers
        if skip >= len(y):
            g["fed16"] += len(y)
            return
        if skip > 0:
            g["fed16"] += skip
            y = y[skip:]
        buf = np.concatenate([g["buf"], y.astype(np.float32)])
        if self._model is None:
            self._model = self.make_model()
        n = len(buf) - len(buf) % STEP
        th = self.threshold()
        for i in range(0, n, STEP):
            s = self.score(self._model.predict(buf[i:i + STEP].astype(np.int16)))
            r["best"] = max(r["best"], s)
            if s >= th:
                r["hit"] = (g["fed16"] + i + STEP) / 16000
                self.log(f"wake word while receiving (score {s:.2f}) at {r['hit']:.1f}s of the transmission")
                n = i + STEP
                break
        g["fed16"] += n
        g["buf"] = buf[n:] if r["hit"] is None else np.zeros(0, np.float32)
