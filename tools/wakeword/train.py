"""Train the wake-word classifier with openWakeWord's own Model/auto_train on precomputed features.

usage: train.py MODEL_NAME [layer_dim] [steps] [max_negative_weight]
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


class Batches:
    def __init__(self, n_per, seed=0):
        self.rng = np.random.default_rng(seed)
        self.pos = np.load(FEAT / "pos_train.npy")
        self.neg = {k: load_seq(k) for k in n_per if k != "pos"}
        self.n_per = n_per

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
    X_train = Batches(n_per)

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

    oww = Model(n_classes=1, input_shape=(16, 96), model_type="dnn", layer_dim=layer_dim,
                seconds_per_example=1280 * 16 / 16000)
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
