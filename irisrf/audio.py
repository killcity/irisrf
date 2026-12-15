"""Audio helpers: WAV in and out, resampling, the soft limiter, cutting long answers at a pause, Morse code.

Everything the node plays is 8 kHz, 16-bit mono (what app_rpt's localplay and the radio channel use).
"""

from __future__ import annotations

import io
import wave

import numpy as np

RATE = 8000


def read_wav(path_or_bytes) -> tuple[np.ndarray, int]:
    """(int16 mono samples, sample rate). Accepts a path or the bytes of a WAV file."""
    src = io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, (bytes, bytearray)) else path_or_bytes
    with wave.open(src, "rb") as w:
        sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
        x = np.frombuffer(w.readframes(n), np.int16)
    if ch > 1:
        x = x[::ch]
    return x, sr


def wav_bytes(x: np.ndarray, sr: int = RATE) -> bytes:
    bio = io.BytesIO()
    with wave.open(bio, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(np.clip(x, -32767, 32767).astype(np.int16).tobytes())
    return bio.getvalue()


def write_wav(path: str, x: np.ndarray, sr: int = RATE) -> None:
    with open(path, "wb") as f:
        f.write(wav_bytes(x, sr))


def resample(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    """Linear-interpolation resampling (speech on an FM channel doesn't need better); integer up-ratios repeat."""
    if sr_in == sr_out or len(x) == 0:
        return x.astype(np.int16)
    if sr_out > sr_in and sr_out % sr_in == 0:
        return np.repeat(x, sr_out // sr_in).astype(np.int16)
    return np.interp(np.arange(0, len(x), sr_in / sr_out), np.arange(len(x)), x).astype(np.int16)


def louder(x: np.ndarray, gain: float) -> np.ndarray:
    """Raise speech loudness by ``gain`` and round the peaks off softly (tanh) instead of clipping them."""
    y = np.tanh(x.astype(float) * gain / 31000.0) * 31000.0
    return y.astype(np.int16)


def cut_at_pause(x: np.ndarray, max_s: float, sr: int = RATE) -> np.ndarray:
    """An answer longer than ``max_s``: cut at the quietest 100 ms in the last 10 s before the limit (a pause between
    words or sentences), with a 100 ms fade-out."""
    n = int(max_s * sr)
    if len(x) <= n:
        return x
    lo = max(0, n - 10 * sr)
    win, hop = sr // 10, sr // 20
    e = np.array([np.mean(x[i:i + win].astype(float) ** 2) for i in range(lo, n - win, hop)])
    cut = lo + int(np.argmin(e)) * hop + hop
    fade = np.r_[np.ones(cut - win), np.linspace(1, 0, win)]
    return (x[:cut] * fade).astype(np.int16)


MORSE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....", "I": "..",
    "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
    "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-", "Y": "-.--", "Z": "--..",
    "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-", "5": ".....", "6": "-....",
    "7": "--...", "8": "---..", "9": "----.", "/": "-..-.", "?": "..--..", ".": ".-.-.-", ",": "--..--",
}


def morse(text: str, wpm: float = 22.0, tone: float = 750.0, sr: int = RATE, amp: float = 0.5,
          lead_s: float = 0.15, tail_s: float = 0.15) -> np.ndarray:
    """``text`` in Morse code (PARIS timing: a dit is 1.2/wpm s), with 5 ms raised-cosine edges against key clicks."""
    dit = 1.2 / wpm
    edge = int(0.005 * sr)

    def tone_of(units: int) -> np.ndarray:
        n = int(units * dit * sr)
        t = np.arange(n) / sr
        y = np.sin(2 * np.pi * tone * t)
        ramp = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, edge))
        y[:edge] *= ramp
        y[-edge:] *= ramp[::-1]
        return y

    def gap(units: int) -> np.ndarray:
        return np.zeros(int(units * dit * sr))

    out = [np.zeros(int(lead_s * sr))]
    words = text.upper().split()
    for wi, word in enumerate(words):
        letters = [c for c in word if c in MORSE]
        for li, c in enumerate(letters):
            for si, s in enumerate(MORSE[c]):
                out.append(tone_of(1 if s == "." else 3))
                if si < len(MORSE[c]) - 1:
                    out.append(gap(1))
            if li < len(letters) - 1:
                out.append(gap(3))
        if wi < len(words) - 1:
            out.append(gap(7))
    out.append(np.zeros(int(tail_s * sr)))
    return (np.concatenate(out) * amp * 32767).astype(np.int16)


def spell_out(callsign: str) -> str:
    """"N0CALL" -> "N 0 C A L L.", "N0CALL/M" -> "N 0 C A L L stroke M." (how a voice ID should be read; TTS voices may
    read a callsign as a word otherwise)."""
    parts = [" ".join(c for c in p if c.isalnum()) for p in callsign.upper().split("/")]
    return " stroke ".join(p for p in parts if p) + "."


def is_beep(x: np.ndarray, sr: int, max_s: float = 2.5) -> bool:
    """A short transmission that's one steady tone (the repeater's courtesy beep heard back), not speech: a third or
    more of its energy within 15 Hz of one frequency. Speech spreads out (12-14 21:04: the beep 0.30, a 2 s reply 0.09)."""
    n = len(x)
    if n == 0 or n > max_s * sr:
        return False
    y = x.astype(float)
    f = np.abs(np.fft.rfft(y * np.hanning(n)))
    fr = np.fft.rfftfreq(n, 1 / sr)
    if f.sum() <= 0:
        return True
    pk = fr[int(f.argmax())]
    return float(f[(fr > pk - 15) & (fr < pk + 15)].sum() / f.sum()) >= 0.2


def is_cw_id(x: np.ndarray, sr: int) -> bool:
    """True when a transmission is a repeater's Morse ID: one steady tone, keyed on and off, nothing else.

    Speech wanders in pitch; a CW ID sits on one frequency (usually 400-1200 Hz) in every keyed 40 ms frame, nearly all
    of its energy in that one tone, keyed into many separate elements. A person talking over the ID is not one tone, so it still counts as a person.
    Calibrated on a real ID (share 0.90, tonality 0.99) against 95 speech clips (at most 0.57 and 0.68)."""
    x = np.asarray(x)
    x = (x / 32768.0 if np.issubdtype(x.dtype, np.integer) else x).astype(np.float64).ravel()
    n = int(sr * 0.04)
    if n < 16 or len(x) < n * 10 or len(x) > sr * 40:
        return False                          # too short to tell, or far longer than any ID
    fr = np.fft.rfftfreq(n, 1 / sr)
    band = np.where((fr >= 300) & (fr <= 1500))[0]
    voice = (fr >= 200) & (fr <= 3400)
    win = np.hanning(n)
    frames = x[: len(x) // n * n].reshape(-1, n)
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    s = np.abs(np.fft.rfft(frames * win, axis=1)) ** 2
    k = band[s[:, band].argmax(axis=1)]
    idx = np.arange(len(k))
    peak = s[idx, np.maximum(k - 1, 0)] + s[idx, k] + s[idx, np.minimum(k + 1, s.shape[1] - 1)]
    ton = peak / (s[:, voice].sum(axis=1) + 1e-12)
    # halfway between the quiet and the loud (90th percentile: a squelch burst must not set the level)
    on = rms > max(0.004, (np.percentile(rms, 10) + np.percentile(rms, 90)) / 2)
    if on.sum() < 10:
        return False
    m = max(int(sr * 0.01), 1)                # keying, on a 10 ms loudness track (gaps at 25 wpm are 48 ms)
    r10 = np.sqrt(np.mean(x[: len(x) // m * m].reshape(-1, m) ** 2, axis=1))
    floor, loud = np.percentile(r10, 10), np.percentile(r10, 90)
    k10 = r10 > max(0.004, (floor + loud) / 2)
    if loud < 3 * floor or np.count_nonzero(k10[1:] & ~k10[:-1]) < 8:
        return False                          # Morse is keyed: many separate dits and dahs, not one long tone
    f0 = np.median(fr[k[on]])
    share = np.mean(np.abs(fr[k[on]] - f0) <= fr[1] * 1.5)
    return bool(share >= 0.8 and np.median(ton[on]) >= 0.85)
