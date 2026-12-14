"""Train the wake-word classifier with openWakeWord's own Model/auto_train on precomputed features.

usage: train.py MODEL_NAME [layer_dim] [steps] [max_negative_weight] [mine_with.onnx]

With mine_with.onnx (a model from an earlier round), every negative training window that model scores >= 0.02
goes into a "hard" pool that each batch also samples from (hard-negative mining).
Environment: N_BLOCKS (extra hidden layers of the DNN head, default 1), MODEL_TYPE (dnn or rnn, default dnn).
"""
import logging
import os
import sys
from pathlib import Path
from unittest import mock

import numpy as np
import torch

logging.basicConfig(level=logging.INFO, format="%(message)s")

# openwakeword.train imports openwakeword.data, which pulls in heavy augmentation deps we don't use
# (we do our own channel augmentation). Stub them out.
for m in ["speechbrain", "speechbrain.dataio", "speechbrain.dataio.dataio", "speechbrain.processing",
          "speechbrain.processing.signal_processing", "torch_audiomentations", "mutagen", "acoustics"]:
    sys.modules.setdefault(m, mock.MagicMock())
from openwakeword.train import Model  # noqa: E402

ROOT = Path(os.environ.get("WAKE_WORK", Path(__file__).parent / "work"))  # generated data and models go here
FEAT = ROOT / "data" / "feat"


def load_seq(name):
    d = np.load(FEAT / f"{name}.npz")
    return d["frames"], d["starts"]


def mine(neg, model_path, thr=0.02):
    """{set: window starts} that an earlier model scores >= thr."""
    import onnxruntime as ort
    sess = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
    inp = sess.get_inputs()[0].name
    hard = {}
    for k, (fr, st) in neg.items():
        keep = []
        for i in range(0, len(st), 8192):
            s = st[i:i + 8192]
            sc = sess.run(None, {inp: fr[s[:, None] + np.arange(16)[None, :]].astype(np.float32)})[0].reshape(-1)
            keep.append(s[sc >= thr])
        hard[k] = np.concatenate(keep)
        logging.info(f"hard negatives from {k}: {len(hard[k])} of {len(st)}")
    return {k: v for k, v in hard.items() if len(v)}


class Batches:
    def __init__(self, n_per, seed=0, mine_with=None):
        self.rng = np.random.default_rng(seed)
        self.pos = np.load(FEAT / "pos_train.npy")
        if (FEAT / "pos_tx_train.npy").exists():  # positives at a transmission start (features.py tx)
            self.pos = np.concatenate([self.pos, np.load(FEAT / "pos_tx_train.npy")])
        if (FEAT / "pos_low_train.npy").exists():  # positives in heavy hiss (features.py poslow)
            self.pos = np.concatenate([self.pos, np.load(FEAT / "pos_low_train.npy")])
        self.neg = {k: load_seq(k) for k in n_per if k != "pos"}
        self.n_per = n_per
        self.hard = mine(self.neg, mine_with) if mine_with else {}
        self.hard_keys = sorted(self.hard)

    def __iter__(self):
        return self

    def __next__(self):
        xs, ys = [], []
        for k, n in self.n_per.items():
            if k == "pos":
                x = self.pos[self.rng.integers(0, len(self.pos), n)]
                ys.append(np.ones(n))
            else:
                fr, st = self.neg[k]
                s = st[self.rng.integers(0, len(st), n)]
                x = fr[s[:, None] + np.arange(16)[None, :]]
                ys.append(np.zeros(n))
            xs.append(x)
        if self.hard:  # hard negatives: pick a set (weighted by its pool size), then a window
            sizes = np.array([len(self.hard[k]) for k in self.hard_keys], dtype=float)
            ks = self.rng.choice(len(self.hard_keys), 256, p=sizes / sizes.sum())
            for j in np.unique(ks):
                fr, st = self.neg[self.hard_keys[j]]
                s = self.hard[self.hard_keys[j]][self.rng.integers(0, len(self.hard[self.hard_keys[j]]), np.sum(ks == j))]
                xs.append(fr[s[:, None] + np.arange(16)[None, :]])
                ys.append(np.zeros(len(s)))
        return torch.from_numpy(np.concatenate(xs).astype(np.float32)), torch.from_numpy(np.concatenate(ys).astype(np.float32))


def main():
    name = sys.argv[1]
    layer_dim = int(sys.argv[2]) if len(sys.argv) > 2 else 32
    steps = int(sys.argv[3]) if len(sys.argv) > 3 else 30000
    max_w = float(sys.argv[4]) if len(sys.argv) > 4 else 1500
    torch.manual_seed(0)
    n_per = {"pos": 256, "adv_train": 256, "ham_train": 128, "noise_train": 64, "libri_train": 512}
    for extra in ("adv2_train", "speech_train"):   # optional negative sets
        if (FEAT / f"{extra}.npz").exists():
            n_per[extra] = 160
    for p in sorted(FEAT.glob("neg_*_train.npz")):  # extra negatives (features.py neg)
        n_per[p.stem] = 64
    for extra, n in (("adv_tx", 128), ("adv2_tx", 64), ("ham_tx", 64), ("libri_tx", 128),
                     ("librimore_train", 256), ("librimore_tx", 128)):  # transmission starts, more LibriSpeech
        if (FEAT / f"{extra}.npz").exists():
            n_per[extra] = n
    X_train = Batches(n_per, mine_with=sys.argv[5] if len(sys.argv) > 5 else None)

    pv = np.load(FEAT / "pos_val.npy").astype(np.float32)
    av = np.load(FEAT / "adv_val.npy").astype(np.float32)
    X_val = torch.utils.data.DataLoader(torch.utils.data.TensorDataset(
        torch.from_numpy(np.concatenate([pv, av])),
        torch.from_numpy(np.concatenate([np.ones(len(pv)), np.zeros(len(av))]).astype(np.float32))),
        batch_size=len(pv) + len(av))
    fr, st = load_seq("libri_fpval")
    fpx = fr[st[:, None] + np.arange(16)[None, :]].astype(np.float32)
    X_fp = torch.utils.data.DataLoader(torch.utils.data.TensorDataset(
        torch.from_numpy(fpx), torch.zeros(len(fpx))), batch_size=len(fpx))

    oww = Model(n_classes=1, input_shape=(16, 96), model_type=os.environ.get("MODEL_TYPE", "dnn"), layer_dim=layer_dim,
                n_blocks=int(os.environ.get("N_BLOCKS", 1)), seconds_per_example=1280 * 16 / 16000)
    best = oww.auto_train(X_train=X_train, X_val=X_val, false_positive_val_data=X_fp, steps=steps,
                          max_negative_weight=max_w, target_fp_per_hour=0.2)
    out = ROOT / "models" / "trained"
    out.mkdir(parents=True, exist_ok=True)
    best = best.to("cpu").eval()
    torch.save(best.state_dict(), out / f"{name}.pt")
    torch.onnx.export(best, torch.rand(1, 16, 96), str(out / f"{name}.onnx"), opset_version=13,
                      input_names=["input"], output_names=[name], dynamo=False,
                      dynamic_axes={"input": {0: "batch"}, name: {0: "batch"}})
    print("saved", out / f"{name}.onnx")


if __name__ == "__main__":
    main()
