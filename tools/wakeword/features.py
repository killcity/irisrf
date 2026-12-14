"""Apply the radio channel to all clips and compute openWakeWord embedding features.

Outputs to data/feat/:
  pos_train.npy / pos_val.npy           (N,16,96) fixed 2 s windows, phrase ending 0-200 ms before window end
  pos_test.npz                          per-clip frame sequences (3 s, phrase in the middle-ish) for recall eval
  <neg>.npz  frames (T,96) float16 + starts (valid 16-frame window starts) for negatives
  tx* sets   the same clips as a recording of a whole transmission starts: digital silence, squelch opening,
             computed in streaming mode from a freshly reset openWakeWord (exactly what the node's detector sees)
    pos_tx_train.npy   (N,16,96) windows ending 0-200 ms after the phrase
    <set>_tx.npz       negatives (all windows); *_tx_test.npz per-clip sequences for eval (c0, c1, ...)
"""
import glob
import os
import random
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

sys.path.insert(0, str(Path(__file__).parent))
from channel import SR, radio_channel, synth_nonspeech, to_int16, tx_start  # noqa: E402

ROOT = Path(os.environ.get("WAKE_WORK", Path(__file__).parent / "work"))  # generated data and models go here
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "feat"
LIBRI = Path(os.environ.get("LIBRISPEECH", ROOT / "LibriSpeech"))  # dev-clean, test-clean (CC BY 4.0, openslr.org/12)

_F = None


def F():
    global _F
    if _F is None:
        from openwakeword.utils import AudioFeatures
        _F = AudioFeatures(ncpu=1)
    return _F


def load16(path):
    x, sr = sf.read(path, dtype="float32", always_2d=False)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != SR:
        g = np.gcd(sr, SR)
        x = signal.resample_poly(x, SR // g, sr // g).astype(np.float32)
    return x


def embed(x_float):
    return F()._get_embeddings(to_int16(x_float)).astype(np.float32)


def stream_embed(x_float):
    """Embeddings as the node computes them: reset openWakeWord, feed 80 ms chunks. Returns (15 + n_chunks, 96):
    the 15 frames left from the reset state, then one frame per chunk (window j = rows j..j+15 is the input
    of the j-th predict() call; openWakeWord forces the first 5 predictions to 0)."""
    f = F()
    f.reset()
    init = f.feature_buffer[-15:].copy()
    x = to_int16(x_float)
    out = []
    for i in range(0, len(x) - 1280 + 1, 1280):
        f(x[i:i + 1280])
        out.append(f.feature_buffer[-1].copy())
    return np.concatenate([init, np.array(out).reshape(-1, 96)]).astype(np.float32)


def perturb(x, rng, p=0.6):
    """Speed perturbation (changes tempo and pitch together), factor 0.85..1.15."""
    if rng.random() >= p:
        return x
    f = rng.uniform(0.85, 1.15)
    return signal.resample_poly(x, 100, int(round(100 * f))).astype(np.float32)


# ---- workers -------------------------------------------------------------------------------
def w_pos_fixed(args):
    path, seed, total = args[:3]
    rng = np.random.default_rng(seed)
    x = load16(path)
    if len(args) > 3 and args[3]:
        x = perturb(x, rng)
    end = total - int(rng.uniform(0, 0.2) * SR)
    x = x[-(end - 160):] if len(x) > end - 160 else x
    buf = np.zeros(total, dtype=np.float32)
    buf[end - len(x):end] = x
    snr = rng.uniform(*args[4]) if len(args) > 4 else None
    return embed(radio_channel(buf, rng, snr_db=snr))


def w_pos_eval(args):
    path, seed = args
    rng = np.random.default_rng(seed)
    x = load16(path)
    total = 3 * SR
    x = x[-(total - SR):] if len(x) > total - SR else x
    buf = np.zeros(total, dtype=np.float32)
    end = total - int(rng.uniform(0.3, 0.8) * SR)
    buf[end - len(x):end] = x
    return embed(radio_channel(buf, rng))


def w_neg_clip(args):
    """Short negative clip, padded with silence (hiss after channel); all windows used."""
    path, seed = args[:2]
    rng = np.random.default_rng(seed)
    x = load16(path)
    if len(args) > 2 and args[2]:
        x = perturb(x, rng)
    lead = int(rng.uniform(0.3, 1.2) * SR)
    tail = int(rng.uniform(0.1, 0.6) * SR)
    n = max(lead + len(x) + tail, int(2.2 * SR))
    buf = np.zeros(n, dtype=np.float32)
    buf[n - tail - len(x):n - tail] = x
    return embed(radio_channel(buf, rng))


def tx_clip(x, rng, lead=(0.0, 0.6), tail=(0.1, 0.6)):
    """A short clip as a whole transmission: [digital silence][squelch opening][hiss][speech][hiss]."""
    a = int(rng.uniform(*lead) * SR)
    buf = np.zeros(a + len(x) + int(rng.uniform(*tail) * SR), dtype=np.float32)
    buf[a:a + len(x)] = x
    y, shift = tx_start(radio_channel(buf, rng), rng, max_skip=a)
    return y, a + len(x) + shift  # audio, sample where the speech ends


def w_pos_tx(args):
    """Positive window right after the phrase, from a transmission start (training)."""
    path, seed = args[:2]
    rng = np.random.default_rng(seed)
    x = load16(path)
    if len(args) > 2 and args[2]:
        x = perturb(x, rng)
    y, end = tx_clip(x, rng, tail=(0.25, 0.4))
    seq = stream_embed(y)
    k = int(np.ceil((end + rng.uniform(0, 0.2) * SR) / 1280)) - 1  # predict() call that has seen the phrase end
    k = min(max(k, 0), len(seq) - 16)
    return seq[k:k + 16]


def w_tx(args):
    """Whole-transmission sequence (streaming) for negatives and for eval."""
    path, seed = args[:2]
    rng = np.random.default_rng(seed)
    x = load16(path)
    if len(args) > 2 and args[2]:
        x = perturb(x, rng)
    if len(args) > 3 and args[3]:  # long utterance: at most the first N seconds
        x = x[:int(args[3] * SR)]
    return stream_embed(tx_clip(x, rng)[0])


def w_long(args):
    """Long speech (LibriSpeech utterance) with a short hiss lead-in."""
    path, seed, channel = args
    rng = np.random.default_rng(seed)
    x = load16(path)
    lead = int(rng.uniform(0.2, 0.8) * SR)
    buf = np.concatenate([np.zeros(lead, dtype=np.float32), x, np.zeros(int(0.3 * SR), dtype=np.float32)])
    if channel:
        buf = radio_channel(buf, rng)
    else:
        buf = buf / (np.abs(buf).max() + 1e-9) * 0.5
    return embed(buf)


def w_noise(args):
    seed, = args
    rng = np.random.default_rng(seed)
    x = synth_nonspeech(rng, rng.uniform(2.5, 8.0))
    return embed(radio_channel(x, rng, snr_db=rng.uniform(-5, 30)))


# ---- helpers -------------------------------------------------------------------------------
def run(fn, tasks, nproc=16):
    with Pool(nproc) as p:
        return p.map(fn, tasks, chunksize=8)


def save_seq(name, seqs, stride):
    frames, starts, off, kept = [], [], 0, []
    for j, s in enumerate(seqs):
        if s.ndim != 2 or s.shape[0] < 16:
            continue
        kept.append(j)
        frames.append(s)
        starts.extend(range(off, off + s.shape[0] - 16 + 1, stride))
        off += s.shape[0]
    frames = np.concatenate(frames).astype(np.float16)
    np.savez(OUT / f"{name}.npz", frames=frames, starts=np.array(starts, dtype=np.int64), kept=np.array(kept))
    print(f"{name}: {len(seqs)} items, {frames.shape[0]} frames, {len(starts)} windows", flush=True)


def files(*dirs):
    out = []
    for d in dirs:
        out += sorted(glob.glob(str(RAW / d / "*.wav")))
    return out


def libri_split():
    dev = sorted(glob.glob(str(LIBRI / "dev-clean" / "*" / "*" / "*.flac")))
    spk = sorted({Path(f).parts[-3] for f in dev})
    rnd = random.Random(0)
    val_spk = set(rnd.sample(spk, max(4, len(spk) // 10)))
    tr = [f for f in dev if Path(f).parts[-3] not in val_spk]
    va = [f for f in dev if Path(f).parts[-3] in val_spk]
    te = sorted(glob.glob(str(LIBRI / "test-clean" / "*" / "*" / "*.flac")))
    tr += sorted(glob.glob(str(LIBRI / "dev-other" / "*" / "*" / "*.flac")))
    return tr, va, te


def save_clips(name, seqs, names):
    np.savez(OUT / f"{name}.npz", **{f"c{i}": q.astype(np.float16) for i, q in enumerate(seqs)}, names=np.array(names))
    print(name, len(seqs), flush=True)


def main(which):
    OUT.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(1)
    seed = [1000]

    def seeds(n):
        seed[0] += n
        return range(seed[0] - n, seed[0])

    if "pos" in which:
        pos = files("piper_pos_train", "piper_posctx_train")
        rnd.shuffle(pos)
        val, tr = pos[:400], pos[400:]
        tasks = [(f, s, 32000, True) for f, s in zip(tr * 3, seeds(3 * len(tr)))]
        X = np.stack(run(w_pos_fixed, tasks))
        np.save(OUT / "pos_train.npy", X.astype(np.float16))
        Xv = np.stack(run(w_pos_fixed, [(f, s, 32000) for f, s in zip(val, seeds(len(val)))]))
        np.save(OUT / "pos_val.npy", Xv.astype(np.float16))
        print("pos_train", X.shape, "pos_val", Xv.shape, flush=True)
        te = files("piper_pos_test", "piper_posctx_test")
        seqs = run(w_pos_eval, [(f, 10_000_000 + i) for i, f in enumerate(te)])
        np.savez(OUT / "pos_test.npz", feats=np.stack(seqs).astype(np.float16), names=np.array(te))
        print("pos_test", len(seqs), flush=True)
    if "adv" in which:
        a = files("piper_adv_train")
        rnd.shuffle(a)
        val, tr = a[:400], a[400:]
        save_seq("adv_train", run(w_neg_clip, [(f, s, True) for f, s in zip(tr * 2, seeds(2 * len(tr)))]), 1)
        # balanced val negatives: fixed 2 s windows like positives
        Xv = np.stack(run(w_pos_fixed, [(f, s, 32000) for f, s in zip(val, seeds(len(val)))]))
        np.save(OUT / "adv_val.npy", Xv.astype(np.float16))
        te = files("piper_adv_test")
        seqs = run(w_neg_clip, [(f, 20_000_000 + i) for i, f in enumerate(te)])
        np.savez(OUT / "adv_test.npz", **{f"c{i}": s.astype(np.float16) for i, s in enumerate(seqs)},
                 names=np.array(te))
        print("adv_test", len(seqs), flush=True)
    if "adv2" in which:
        tr = files("piper_adv2_train")
        save_seq("adv2_train", run(w_neg_clip, [(f, s, True) for f, s in zip(tr, seeds(len(tr)))]), 1)
        sp = files("piper_speech_train")   # optional: general sentences spoken by the generator
        if sp:
            save_seq("speech_train", run(w_neg_clip, [(f, s, True) for f, s in zip(sp, seeds(len(sp)))]), 2)
        te = files("piper_adv2_test")
        seqs = run(w_neg_clip, [(f, 40_000_000 + i) for i, f in enumerate(te)])
        np.savez(OUT / "adv2_test.npz", **{f"c{i}": s.astype(np.float16) for i, s in enumerate(seqs)},
                 names=np.array(te))
    if "ham" in which:
        tr = files("piper_ham_train")
        save_seq("ham_train", run(w_neg_clip, [(f, s) for f, s in zip(tr, seeds(len(tr)))]), 2)
        te = files("piper_ham_test")
        save_seq("ham_test", run(w_neg_clip, [(f, s) for f, s in zip(te, seeds(len(te)))]), 1)
    if "neg" in which:  # extra negatives: any data/raw/piper_neg_<x>/ (e.g. clips made for another wake phrase)
        for d in sorted(glob.glob(str(RAW / "piper_neg_*"))):
            tr = files(Path(d).name)
            save_seq(Path(d).name[6:] + "_train", run(w_neg_clip, [(f, s, True) for f, s in zip(tr, seeds(len(tr)))]), 2)
    if "negtest" in which:  # extra negative TEST sets: data/raw/piper_negtest_<x>/ (eval.py reports their false accepts)
        for d in sorted(glob.glob(str(RAW / "piper_negtest_*"))):
            te, name = files(Path(d).name), Path(d).name[6:]
            save_clips(name, run(w_neg_clip, [(f, 80_000_000 + i) for i, f in enumerate(te)]), te)
            save_clips(name + "_tx", run(w_tx, [(f, 90_000_000 + i) for i, f in enumerate(te)]), te)
    if "noise" in which:
        save_seq("noise_train", run(w_noise, [(s,) for s in seeds(2000)]), 2)
    if "poslow" in which:  # extra positives in heavy FM hiss (5-12 dB SNR), where recall is lowest
        pos = files("piper_pos_train", "piper_posctx_train")
        X = np.stack(run(w_pos_fixed, [(f, s, 32000, True, (5, 12)) for f, s in zip(pos, seeds(len(pos)))]))
        np.save(OUT / "pos_low_train.npy", X.astype(np.float16))
        print("pos_low_train", X.shape, flush=True)
    if "tx" in which or "txpos" in which:  # transmission starts (digital silence, squelch opening), streaming
        tr = files("piper_pos_train", "piper_posctx_train") * 2
        X = np.stack(run(w_pos_tx, [(f, s, True) for f, s in zip(tr, seeds(len(tr)))]))
        np.save(OUT / "pos_tx_train.npy", X.astype(np.float16))
        print("pos_tx_train", X.shape, flush=True)
    if "tx" in which:
        for d, name, k in [("piper_adv_train", "adv_tx", 1), ("piper_adv2_train", "adv2_tx", 1),
                           ("piper_ham_train", "ham_tx", 1)]:
            tr = files(d)
            if tr:
                save_seq(name, run(w_tx, [(f, s, True) for f, s in zip(tr, seeds(len(tr)))]), k)
        tr, va, te = libri_split()
        save_seq("libri_tx", run(w_tx, [(f, s, True, 8.0) for f, s in zip(tr, seeds(len(tr)))]), 2)
    if "txtest" in which:
        for d, name in [("piper_pos_test", "pos_tx_test"), ("piper_posctx_test", "posctx_tx_test"),
                        ("piper_adv_test", "adv_tx_test"), ("piper_adv2_test", "adv2_tx_test"),
                        ("piper_ham_test", "ham_tx_test")]:
            te = files(d)
            if te:
                save_clips(name, run(w_tx, [(f, 50_000_000 + i) for i, f in enumerate(te)]), te)
        tr, va, te = libri_split()
        save_seq("libri_test_tx", run(w_tx, [(f, 60_000_000 + i, False, 12.0) for i, f in enumerate(te)]), 1)
    if "libri" in which:
        tr, va, te = libri_split()
        print("libri utts train/val/test", len(tr), len(va), len(te), flush=True)
        save_seq("libri_train", run(w_long, [(f, s, True) for f, s in zip(tr * 2, seeds(2 * len(tr)))]), 3)
        save_seq("libri_fpval", run(w_long, [(f, s, True) for f, s in zip(va, seeds(len(va)))]), 1)
    if "librimore" in which:  # LibriSpeech training subsets (train-clean-100, ...) if present: more negative hours
        tr = sorted(glob.glob(str(LIBRI / "train-*" / "*" / "*" / "*.flac")))
        print("libri train-* utts", len(tr), flush=True)
        save_seq("librimore_train", run(w_long, [(f, s, True) for f, s in zip(tr, seeds(len(tr)))]), 3)
        sub = random.Random(2).sample(tr, min(len(tr), 10000))
        save_seq("librimore_tx", run(w_tx, [(f, s, True, 8.0) for f, s in zip(sub, seeds(len(sub)))]), 2)
    if "test" in which:
        tr, va, te = libri_split()
        save_seq("libri_test_radio", run(w_long, [(f, s, True) for f, s in zip(te, seeds(len(te)))]), 1)
        save_seq("libri_test_clean", run(w_long, [(f, s, False) for f, s in zip(te, seeds(len(te)))]), 1)
    if "testother" in which:
        to = sorted(glob.glob(str(LIBRI / "test-other" / "*" / "*" / "*.flac")))
        save_seq("libri_testother_radio", run(w_long, [(f, 30_000_000 + i, True) for i, f in enumerate(to)]), 1)


if __name__ == "__main__":
    main(sys.argv[1:] or ["pos", "adv", "ham", "noise", "libri", "test"])
