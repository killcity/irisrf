"""Generate TTS clips with the piper-sample-generator LibriTTS-R multi-speaker generator.

Random speaker pairs (SLERP-mixed) drawn from a speaker-id range, so train/test can use
disjoint speaker sets.  Output: 16-bit WAV at 22050 Hz.

usage: gen_piper.py OUTDIR N train|test SPK_HI SEED TEXT [TEXT ...]
       (speaker ids < SPK_HI; test split = ids divisible by 6, train = the rest)
       (a TEXT starting with @ is a file with one phrase per line)
"""
import gc
import json
import os
import random
import sys
import wave
from pathlib import Path

import numpy as np
import torch
from piper_sample_generator.__main__ import generate_audio, get_phonemes

# piper-sample-generator (MIT, pip install piper-sample-generator) and its LibriTTS-R generator checkpoint
# (trained on LibriTTS-R, CC BY 4.0): https://github.com/rhasspy/piper-sample-generator/releases
MODEL = Path(os.environ.get("PIPER_GENERATOR", Path(__file__).parent / "work" / "en_US-libritts_r-medium.pt"))


def main():
    out, n, split, hi, seed = sys.argv[1], int(sys.argv[2]), sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
    pool = [i for i in range(hi) if (i % 6 == 0) == (split == "test")]
    texts = []
    for t in sys.argv[6:]:
        if t.startswith("@"):
            texts += [l.strip() for l in open(t[1:]) if l.strip()]
        else:
            texts.append(t)
    rng = random.Random(seed)
    torch.manual_seed(seed)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    model = torch.load(MODEL, weights_only=False)
    model.eval()
    dev = torch.device("mps") if torch.backends.mps.is_available() else torch.device("cpu")
    model.to(dev)
    config = json.load(open(f"{MODEL}.json"))
    voice = config["espeak"]["voice"]
    sr = config["audio"]["sample_rate"]
    bs = 16
    idx = 0
    while idx < n:
        b = min(bs, n - idx)
        s1 = torch.LongTensor([rng.choice(pool) for _ in range(b)]).to(dev)
        s2 = torch.LongTensor([rng.choice(pool) for _ in range(b)]).to(dev)
        slerp_w = rng.uniform(0.0, 1.0)
        length_scale = rng.choice([0.6, 0.65, 0.7, 0.8, 0.9, 1.0, 1.0, 1.1, 1.2, 1.35, 1.5])
        noise_scale = rng.choice([0.5, 0.667, 0.75, 0.85, 1.0])
        noise_w = rng.choice([0.6, 0.8, 1.0])
        bt = [rng.choice(texts) for _ in range(b)]
        ids = [get_phonemes(voice, config, t) for t in bt]
        m = max(len(x) for x in ids)
        ids = [x + [1] * (m - len(x)) for x in ids]
        with torch.no_grad():
            audio, ph = generate_audio(model, s1, s2, ids, slerp_w, noise_scale, noise_w, length_scale, None)
            for i in range(audio.shape[0]):
                last = int(ph[i].flatten().sum().item())
                audio[i, 0, last + 1:] = 0
            a = audio.cpu().numpy()
        if dev.type == "mps":
            torch.mps.empty_cache()
            gc.collect()
        for i in range(a.shape[0]):
            x = a[i].flatten()
            x = np.trim_zeros(x)
            peak = np.abs(x).max() + 1e-9
            x = (x / peak * 0.9 * 32767).astype(np.int16)
            fn = f"p{seed}_{idx:05d}.wav"
            with open(out / "manifest.tsv", "a") as mf:
                mf.write(f"{fn}\t{bt[i]}\n")
            with wave.open(str(out / fn), "wb") as w:
                w.setframerate(sr)
                w.setsampwidth(2)
                w.setnchannels(1)
                w.writeframes(x.tobytes())
            idx += 1
        if idx % 320 == 0:
            print(idx, flush=True)


if __name__ == "__main__":
    main()
