"""The acknowledgement sounds ("chirps"), made from formulas so no audio files need to be shipped or licensed.

IrisRF writes ack_<id>.wav into the play directory at start-up (8 kHz, 16-bit mono). ``tools/make_sounds.py`` writes
the same files into sounds/ for previewing.
"""

from __future__ import annotations

import numpy as np

from .audio import RATE, morse

SR = RATE

# id, name, description (shown on the web page)
SOUNDS: list[tuple[str, str, str]] = [
    ("chirp", "Rising chirp", "two quick rising tones"),
    ("morse_r", "Morse R", "·−· means \"received\" in CW"),
    ("quindar", "Quindar tone", "the Apollo-era beep, 2525 Hz"),
    ("scifi", "Sci-fi blip", "three fast rising notes"),
    ("robot", "Robot burble", "a playful warble"),
    ("sweep", "Soft sweep", "a smooth rising whoop"),
    ("cyberpunk", "Cyberpunk", "detuned synth dive, glitch stutter, digital blip"),
    ("bell", "Bell", "one bell ding with its octave"),
    ("bell_rise", "Bell rise", "two bell notes rising, E then B"),
    ("bell_trio", "Bell trio", "a quick three-note bell arpeggio"),
    ("bell_soft", "Bell soft", "a soft bell chord with a little echo"),
    ("bell_alert", "Bell alert", "up and back down"),
    ("jingle", "Jingle bells", "sleigh bells and the first notes of Jingle Bells (holiday mode)"),
]


def _t(secs: float) -> np.ndarray:
    return np.arange(int(secs * SR)) / SR


def _env(n: int, attack: float = 0.005, release: float = 0.02) -> np.ndarray:
    """Linear attack/release envelope (no clicks at the edges)."""
    e = np.ones(n)
    a, r = max(1, int(attack * SR)), max(1, int(release * SR))
    e[:a] = np.linspace(0, 1, a)
    e[-r:] = np.minimum(e[-r:], np.linspace(1, 0, r))
    return e


def _tone(f: float, secs: float) -> np.ndarray:
    t = _t(secs)
    return np.sin(2 * np.pi * f * t) * _env(len(t))


def _sweep(f0: float, f1: float, secs: float) -> np.ndarray:
    t = _t(secs)
    f = np.linspace(f0, f1, len(t))
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(len(t), 0.01, 0.05)


def _gap(secs: float) -> np.ndarray:
    return np.zeros(int(secs * SR))


def _bells(notes: list[tuple[float, float]], secs: float, decay: float = 7.0, octave: float = 0.35,
           echo: float = 0.0) -> np.ndarray:
    """A sum of struck bells: each note (frequency f, start d) is sin(2*pi*f*(t-d)) * exp(-decay*(t-d)) for t >= d,
    plus its octave (2f) a little quieter and decaying faster; optional echo (a delayed, quieter copy)."""
    t = _t(secs)
    y = np.zeros_like(t)
    for f, d in notes:
        u = t - d
        on = u >= 0
        y[on] += np.sin(2 * np.pi * f * u[on]) * np.exp(-decay * u[on])
        y[on] += octave * np.sin(2 * np.pi * 2 * f * u[on]) * np.exp(-1.6 * decay * u[on])
    if echo:
        k = int(0.12 * SR)
        y[k:] += echo * y[:-k]
    att = int(0.003 * SR)
    y[:att] *= np.linspace(0, 1, att)
    y[-int(0.05 * SR):] *= np.linspace(1, 0, int(0.05 * SR))
    return y


def _make(sound_id: str) -> np.ndarray:
    if sound_id == "chirp":          # two tones, 880 then 1320 Hz
        return np.concatenate([_tone(880, 0.12), _gap(0.04), _tone(1320, 0.16)])
    if sound_id == "morse_r":        # R (.-.) at 750 Hz, about 25 wpm
        return morse("R", wpm=25, tone=750, amp=1.0, lead_s=0.02, tail_s=0.02) / 32767.0
    if sound_id == "quindar":        # the 2525 Hz "intro tone", 250 ms
        return np.concatenate([_gap(0.045), _tone(2525, 0.25), _gap(0.045)])
    if sound_id == "scifi":          # three fast rising notes
        return np.concatenate([_tone(1200, 0.08), _gap(0.025), _tone(1600, 0.08), _gap(0.025), _tone(2100, 0.10)])
    if sound_id == "robot":          # FM warble: an 800 Hz carrier wobbled by a 22 Hz sine, pitch stepping up
        t = _t(0.47)
        fc = np.where(t < 0.22, 700, 1000)
        f = fc + 180 * np.sin(2 * np.pi * 22 * t)
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(len(t), 0.01, 0.04)
    if sound_id == "sweep":          # smooth rising whoop, 500 -> 2200 Hz
        return _sweep(500, 2200, 0.35)
    if sound_id == "cyberpunk":
        return _cyberpunk()
    if sound_id == "bell":           # one ding with its octave (A5)
        return _bells([(880, 0.0)], 0.95, decay=6.0)
    if sound_id == "bell_rise":      # E6 then B6
        return _bells([(1318.5, 0.0), (1975.5, 0.14)], 0.95, decay=6.5)
    if sound_id == "bell_trio":      # quick C-E-G arpeggio
        return _bells([(1046.5, 0.0), (1318.5, 0.09), (1568.0, 0.18)], 0.9, decay=7.0)
    if sound_id == "bell_soft":      # soft chord, low octave partial, a little echo
        return 0.8 * _bells([(659.3, 0.0), (830.6, 0.02), (987.8, 0.04)], 0.85, decay=5.0, octave=0.15, echo=0.3)
    if sound_id == "bell_alert":     # up and back down
        return _bells([(987.8, 0.0), (1318.5, 0.12), (987.8, 0.24)], 0.95, decay=7.5)
    if sound_id == "jingle":
        return _jingle()
    raise KeyError(sound_id)


def _sleigh(secs: float, rate: float = 9.0, seed: int = 7) -> np.ndarray:
    """Sleigh bells: quick shakes of small, inharmonic jingles (a few high partials, fast decay, a little noise)."""
    rng = np.random.default_rng(seed)
    t = _t(secs)
    y = np.zeros_like(t)
    for k in range(int(secs * rate)):
        d = k / rate + rng.uniform(0, 0.02)
        u = t - d
        on = u >= 0
        for f in (3900, 5230, 6350):
            ff = f * rng.uniform(0.97, 1.03)
            y[on] += 0.3 * np.sin(2 * np.pi * min(ff, 3900) * u[on]) * np.exp(-38 * u[on])   # 8 kHz audio: <= 3.9 kHz
        y[on] += 0.15 * rng.standard_normal(on.sum()) * np.exp(-60 * u[on])
    return y * _env(len(t), 0.01, 0.08)


def _jingle() -> np.ndarray:
    """Sleigh bells, then the opening of Jingle Bells (James Lord Pierpont, 1857: public domain) on bells:
    E E E-, E E E-, E G C D E-."""
    E, G, C, D = 659.3, 784.0, 523.3, 587.3
    q = 0.2
    seq = [(E, 0), (E, 1), (E, 2), (E, 4), (E, 5), (E, 6), (E, 8), (G, 9), (C, 10), (D, 10.75), (E, 11.5)]
    tune = _bells([(f, b * q) for f, b in seq], 13.5 * q, decay=5.0, octave=0.3)
    bells = _sleigh(len(tune) / SR + 0.6)
    y = np.zeros(len(bells))
    y[:len(tune)] += tune
    y += 0.35 * bells
    return np.concatenate([_sleigh(0.6) * 0.6, y])


def _cyberpunk() -> np.ndarray:
    """Two detuned square waves diving in pitch, bit-crushed, a stutter (the start repeated), and a high blip."""
    t = _t(0.26)
    f = 1400 * np.exp(-6.0 * t) + 300          # pitch dive
    ph1 = np.cumsum(f) / SR
    ph2 = np.cumsum(f * 1.012) / SR            # detuned partner
    sq = np.sign(np.sin(2 * np.pi * ph1)) + np.sign(np.sin(2 * np.pi * ph2))
    dive = 0.35 * sq * _env(len(t), 0.003, 0.03)
    dive = np.round(dive * 8) / 8              # bitcrush: 4-ish bits
    hold = 3                                   # and sample-rate reduction
    dive = np.repeat(dive[::hold], hold)[:len(dive)]
    stutter = np.concatenate([dive[:int(0.03 * SR)], _gap(0.012)] * 2)
    blip = 0.6 * _tone(3000, 0.05)
    return np.concatenate([stutter, dive, _gap(0.04), blip, _gap(0.02)])


def make(sound_id: str, peak: float = 0.7) -> np.ndarray:
    """One sound as 8 kHz int16, normalized to ``peak`` of full scale."""
    y = _make(sound_id).astype(float)
    y = y / (np.abs(y).max() + 1e-9) * peak
    return (y * 32767).astype(np.int16)


def ids() -> list[str]:
    return [s[0] for s in SOUNDS]


THINKING_VARIANTS = 6


def thinking(variant: int, secs: float = 1.0, peak: float = 0.35) -> np.ndarray:
    """"Computing" bleeps for while the answer is being made: short soft tones at random pitches, like an old
    computer's front panel. Each variant is different but always the same (seeded), so they can rotate."""
    rng = np.random.default_rng(1000 + variant)
    out, n = [], int(secs * SR)
    scale = [523.3, 587.3, 659.3, 784.0, 880.0, 1046.5, 1174.7, 1318.5, 1568.0]   # C major pentatonic-ish
    while sum(len(x) for x in out) < n:
        f = scale[rng.integers(len(scale))]
        d = rng.choice([0.045, 0.06, 0.08, 0.11])
        t = _t(d)
        tone = (np.sin(2 * np.pi * f * t) + 0.25 * np.sign(np.sin(2 * np.pi * f * t))) * _env(len(t), 0.004, 0.015)
        out += [tone, _gap(rng.choice([0.02, 0.035, 0.05, 0.09]))]
    y = np.concatenate(out)[:n]
    y[-int(0.02 * SR):] *= np.linspace(1, 0, int(0.02 * SR))
    y = y / (np.abs(y).max() + 1e-9) * peak
    return (y * 32767).astype(np.int16)
