"""Evaluate an exported wake-word ONNX classifier on held-out features.

usage: eval.py models/trained/NAME.onnx [thr ...]
"""
import glob
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import onnxruntime as ort
import soundfile as sf

ROOT = Path(os.environ.get("WAKE_WORK", Path(__file__).parent / "work"))  # generated data and models go here
FEAT = ROOT / "data" / "feat"
LIBRI = Path(os.environ.get("LIBRISPEECH", ROOT / "LibriSpeech"))
LIBRI_TEST = str(LIBRI / "test-clean")
REFRACTORY = 19  # frames (~1.5 s) after a detection before another counts


def scorer(path):
    s = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    inp = s.get_inputs()[0].name

    def f(x):
        out = []
        for i in range(0, len(x), 4096):
            out.append(s.run(None, {inp: x[i:i + 4096].astype(np.float32)})[0].reshape(-1))
        return np.concatenate(out) if out else np.zeros(0)
    return f


def windows(seq):
    idx = np.arange(seq.shape[0] - 15)[:, None] + np.arange(16)[None, :]
    return seq[idx]


def events(scores, thr):
    n, last = 0, -10 ** 9
    for i in np.flatnonzero(scores >= thr):
        if i - last > REFRACTORY:
            n += 1
            last = i
    return n


def manifest(names):
    m = {}
    for d in {str(Path(n).parent) for n in names}:
        for p in glob.glob(d + "/manifest.tsv"):
            for line in open(p):
                fn, t = line.rstrip("\n").split("\t")
                m[str(Path(d) / fn)] = t
    return m


def main():
    model = sys.argv[1]
    thrs = [float(t) for t in sys.argv[2:]] or [0.3, 0.5, 0.7, 0.8, 0.9, 0.95]
    f = scorer(model)

    d = np.load(FEAT / "pos_test.npz")
    feats, names = d["feats"].astype(np.float32), d["names"]
    pmax = np.array([f(windows(x)).max() for x in feats])
    src = np.array(["say" if "/say_" in n else "piper" for n in names])

    ham = np.load(FEAT / "ham_test.npz")
    ham_scores = f(windows_all(ham))
    adv = np.load(FEAT / "adv_test.npz")
    adv_names = adv["names"]
    amax = np.array([f(windows(adv[f"c{i}"].astype(np.float32))).max() for i in range(len(adv_names))])
    texts = manifest(adv_names)
    a2max = None
    if (FEAT / "adv2_test.npz").exists():
        a2 = np.load(FEAT / "adv2_test.npz")
        a2max = np.array([f(windows(a2[f"c{i}"].astype(np.float32))).max() for i in range(len(a2["names"]))])

    hours = sum(sf.info(p).duration for p in glob.glob(LIBRI_TEST + "/*/*/*.flac")) / 3600
    res = {}
    for cond in ["radio", "clean"]:
        z = np.load(FEAT / f"libri_test_{cond}.npz")
        res[cond] = seq_scores(f, z)
    to_path = FEAT / "libri_testother_radio.npz"
    if to_path.exists():
        res["other"] = seq_scores(f, np.load(to_path))
        hours_o = sum(sf.info(p).duration for p in glob.glob(str(LIBRI / "test-other/*/*/*.flac"))) / 3600

    print(f"model {model}")
    print(f"positives held-out: {len(pmax)} (piper {np.sum(src=='piper')}, say {np.sum(src=='say')}); "
          f"adversarial held-out: {len(amax)}; ham-phrase held-out windows {len(ham_scores)}; "
          f"LibriSpeech test-clean {hours:.2f} h" + (f", test-other {hours_o:.2f} h" if "other" in res else ""))
    print("thr    recall  r_piper r_say | FA/h radio  FA/h clean  FA/h other-radio | adv FA% | cmu-adv FA% | ham FA(events)")
    for t in thrs:
        r = (pmax >= t).mean()
        rp = (pmax[src == "piper"] >= t).mean()
        rs = (pmax[src == "say"] >= t).mean()
        fr = sum(events(s, t) for s in res["radio"]) / hours
        fc = sum(events(s, t) for s in res["clean"]) / hours
        fa = (amax >= t).mean() * 100
        fo = sum(events(s, t) for s in res["other"]) / hours_o if "other" in res else float("nan")
        print(f"{t:.3f}  {r:.3f}   {rp:.3f}   {rs:.3f} | {fr:8.2f}  {fc:9.2f}  {fo:12.2f}     | {fa:6.1f}% | {(a2max >= t).mean()*100 if a2max is not None else float('nan'):9.1f}%  | {events(ham_scores, t)}")
    t = thrs[len(thrs) // 2] if len(sys.argv) > 2 else 0.5
    by = defaultdict(list)
    for n, s in zip(adv_names, amax):
        by[texts.get(str(n), "?")].append(s >= t)
    worst = sorted(((np.mean(v), k, len(v)) for k, v in by.items()), reverse=True)[:15]
    print(f"adversarial phrases with most false accepts at thr {t}:")
    for m, k, n in worst:
        if m > 0:
            print(f"   {m*100:5.1f}%  ({n:3d} clips)  {k}")
    miss = Counter(Path(str(n)).name.split("_")[1] if "/say_" in n else "piper"
                   for n, s in zip(names, pmax) if s < t)
    print("misses by voice:", dict(miss))


def windows_all(z):
    fr, st = z["frames"].astype(np.float32), z["starts"]
    return fr[st[:, None] + np.arange(16)[None, :]]


def seq_scores(f, z):
    """Score every window; split into contiguous runs (utterances) by start index gaps."""
    fr, st = z["frames"].astype(np.float32), z["starts"]
    sc = f(fr[st[:, None] + np.arange(16)[None, :]])
    breaks = np.flatnonzero(np.diff(st) != 1) + 1
    return np.split(sc, breaks)


if __name__ == "__main__":
    main()
