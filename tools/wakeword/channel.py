"""Narrowband-FM radio channel simulation for wake-word training data.

speech -> optional room reverb / EQ / mic overdrive -> TX audio bandpass
       -> + FM hiss (random tilt, SNR 5..30 dB vs speech)
       -> RX bandpass (300-3400 Hz-ish) -> resample to 8 kHz (optional mu-law, as AllStar/Asterisk)
       -> back to 16 kHz -> random gain
All arrays float32 in [-1, 1] at 16 kHz.
"""
import numpy as np
from scipy import signal

SR = 16000


def _peaking(f0, gain_db, q, sr=SR):
    a = 10 ** (gain_db / 40)
    w0 = 2 * np.pi * f0 / sr
    alpha = np.sin(w0) / (2 * q)
    b = [1 + alpha * a, -2 * np.cos(w0), 1 - alpha * a]
    den = [1 + alpha / a, -2 * np.cos(w0), 1 - alpha / a]
    return np.array(b) / den[0], np.array(den) / den[0]


def _bandpass(x, rng, lo=(250, 400), hi=(2800, 3500)):
    f_lo = rng.uniform(*lo)
    f_hi = rng.uniform(*hi)
    order = int(rng.integers(2, 7))
    sos = signal.butter(order, [f_lo, f_hi], btype="bandpass", fs=SR, output="sos")
    return signal.sosfilt(sos, x)


def _reverb(x, rng):
    rt60 = rng.uniform(0.08, 0.45)
    n = int(rt60 * SR)
    t = np.arange(n) / SR
    rir = rng.standard_normal(n) * np.exp(-6.9 * t / rt60)
    rir[0] = 1.0 / rng.uniform(0.3, 1.0)  # direct path dominance
    rir /= np.sqrt(np.sum(rir ** 2))
    return signal.fftconvolve(x, rir)[: len(x)]


def _mulaw(x, mu=255):
    y = np.sign(x) * np.log1p(mu * np.abs(x)) / np.log1p(mu)
    y = np.round(y * 127) / 127  # 8-bit
    return np.sign(y) * ((1 + mu) ** np.abs(y) - 1) / mu


def speech_rms(x):
    """RMS over the louder frames (rough active-speech level)."""
    f = 320
    n = len(x) // f
    if n == 0:
        return float(np.sqrt(np.mean(x ** 2)) + 1e-9)
    e = np.sqrt(np.mean(x[: n * f].reshape(n, f) ** 2, axis=1))
    thr = 0.1 * e.max()
    act = e[e > thr]
    return float(np.sqrt(np.mean(act ** 2)) + 1e-9)


def radio_channel(x, rng, snr_db=None, p_reverb=0.25, p_eq=0.5, p_drive=0.15, p_mulaw=0.5):
    x = np.asarray(x, dtype=np.float64)
    pk = np.abs(x).max()
    if pk > 0:
        x = x / pk * 0.5
    if rng.random() < p_reverb:
        x = _reverb(x, rng)
    if rng.random() < p_eq:
        for _ in range(int(rng.integers(1, 4))):
            b, a = _peaking(rng.uniform(300, 3200), rng.uniform(-8, 8), rng.uniform(0.5, 2.0))
            x = signal.lfilter(b, a, x)
    if rng.random() < p_drive:
        d = rng.uniform(1.5, 6)
        x = np.tanh(d * x / (np.abs(x).max() + 1e-9)) / np.tanh(d)
    x = _bandpass(x, rng)  # TX audio chain
    srms = speech_rms(x)
    if snr_db is None:
        snr_db = rng.uniform(5, 30)
    noise = rng.standard_normal(len(x))
    tilt = rng.uniform(-0.5, 0.9)  # >0: rising (less de-emphasis), <0: falling
    noise = signal.lfilter([1, -tilt], [1], noise)
    noise *= srms / (np.sqrt(np.mean(noise ** 2)) + 1e-12) / (10 ** (snr_db / 20))
    y = x + noise
    y = _bandpass(y, rng, lo=(280, 350), hi=(3200, 3500))  # RX audio filter
    y8 = signal.resample_poly(y, 1, 2)
    if rng.random() < p_mulaw:
        y8 = y8 / (np.abs(y8).max() + 1e-9) * rng.uniform(0.3, 0.95)
        y8 = _mulaw(y8)
    y = signal.resample_poly(y8, 2, 1)[: len(x)]
    peak_db = rng.uniform(-26, -1)
    y = y / (np.abs(y).max() + 1e-9) * 10 ** (peak_db / 20)
    return np.clip(y, -1, 1).astype(np.float32)


def to_int16(x):
    return (np.clip(x, -1, 1) * 32767).astype(np.int16)


def synth_nonspeech(rng, dur):
    """Radio non-speech: silence (pure hiss after channel), courtesy beeps, CW ID, DTMF, hum, squelch tails."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = np.zeros(n)
    kind = rng.integers(0, 6)
    if kind == 1:  # courtesy beeps
        for _ in range(int(rng.integers(1, 4))):
            s = int(rng.integers(0, max(1, n - 4000)))
            ln = int(rng.uniform(0.05, 0.3) * SR)
            f = rng.uniform(400, 2500)
            x[s:s + ln] += np.sin(2 * np.pi * f * t[: len(x[s:s + ln])])
    elif kind == 2:  # CW
        f = rng.uniform(500, 1000)
        dit = rng.uniform(0.04, 0.08)
        pos = int(rng.uniform(0, 0.3) * SR)
        while pos < n - SR // 10:
            ln = int(dit * SR * (1 if rng.random() < 0.5 else 3))
            x[pos:pos + ln] = np.sin(2 * np.pi * f * t[pos:pos + ln])[: len(x[pos:pos + ln])]
            pos += ln + int(dit * SR * (1 if rng.random() < 0.7 else 3))
    elif kind == 3:  # DTMF
        lows, highs = [697, 770, 852, 941], [1209, 1336, 1477, 1633]
        pos = 0
        while pos < n - SR // 5:
            ln = int(rng.uniform(0.06, 0.2) * SR)
            seg = t[pos:pos + ln]
            x[pos:pos + ln] = (np.sin(2 * np.pi * rng.choice(lows) * seg) + np.sin(2 * np.pi * rng.choice(highs) * seg))
            pos += ln + int(rng.uniform(0.05, 0.2) * SR)
    elif kind == 4:  # hum / heterodyne
        x = np.sin(2 * np.pi * rng.choice([60, 120, 180, 50]) * t) * 0.3 + \
            np.sin(2 * np.pi * rng.uniform(300, 3000) * t) * rng.uniform(0, 0.5)
    elif kind == 5:  # squelch tail: loud noise burst
        s = int(rng.integers(0, max(1, n - SR // 2)))
        ln = int(rng.uniform(0.1, 0.4) * SR)
        x[s:s + ln] = rng.standard_normal(len(x[s:s + ln])) * 3
    # kind 0: nothing -> channel adds hiss only
    if not x.any():
        x = rng.standard_normal(n) * 1e-4
    return x


def tx_start(y, rng, silence=(0.0, 1.5), max_skip=None):
    """How an AllStar/Asterisk recording of a transmission starts: digital silence (exact zeros, no hiss) until
    the squelch/COS opens, then an opening transient (abrupt hiss onset, a noise burst, a click or a short fade)
    and the channel audio, entering at a random point of its lead-in (at most ``max_skip`` samples in, so the
    speech itself is not cut).  Returns (audio, samples prepended).
    """
    n0 = int(rng.uniform(*silence) * SR)
    skip = int(rng.uniform(0, 0.25) * SR) if rng.random() < 0.5 else 0  # squelch opens late: lead-in cut
    skip = min(skip, max(0, len(y) - SR // 2), len(y) if max_skip is None else max_skip)
    y = np.array(y[skip:], dtype=np.float32)
    level = np.abs(y).max() + 1e-9
    kind = rng.integers(0, 4)
    if kind == 1:  # squelch-open noise burst, louder than the hiss
        ln = min(len(y), int(rng.uniform(0.02, 0.15) * SR))
        burst = rng.standard_normal(ln) * level * rng.uniform(0.2, 1.0)
        burst = signal.sosfilt(signal.butter(2, [300, 3400], btype="bandpass", fs=SR, output="sos"), burst)
        y[:ln] += (burst * np.linspace(1, 0.2, ln)).astype(np.float32)
    elif kind == 2:  # click / DC step
        y[0] += level * rng.uniform(0.3, 1.0) * rng.choice([-1, 1])
    elif kind == 3:  # short fade-in
        ln = min(len(y), int(rng.uniform(0.005, 0.04) * SR))
        y[:ln] *= np.linspace(0, 1, ln, dtype=np.float32)
    lead = np.zeros(n0, dtype=np.float32)
    if rng.random() < 0.1:  # +-1 LSB dither instead of exact zeros
        lead = (rng.integers(-1, 2, n0) / 32767).astype(np.float32)
    return np.clip(np.concatenate([lead, y]), -1, 1), n0 - skip
