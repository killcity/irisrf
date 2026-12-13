"""Re-export a trained state_dict to ONNX (dynamic batch). usage: export.py NAME layer_dim [out.onnx]"""
import os
import sys
from pathlib import Path
from unittest import mock

import torch

for m in ["speechbrain", "speechbrain.dataio", "speechbrain.dataio.dataio", "speechbrain.processing",
          "speechbrain.processing.signal_processing", "torch_audiomentations", "mutagen", "acoustics"]:
    sys.modules.setdefault(m, mock.MagicMock())
from openwakeword.train import Model  # noqa: E402

name, ld = sys.argv[1], int(sys.argv[2])
ROOT = Path(os.environ.get("WAKE_WORK", Path(__file__).parent / "work"))
out = sys.argv[3] if len(sys.argv) > 3 else str(ROOT / "models" / "trained" / f"{name}.onnx")
oname = Path(out).stem
m = Model(n_classes=1, input_shape=(16, 96), layer_dim=ld).model
m.load_state_dict(torch.load(ROOT / "models" / "trained" / f"{name}.pt"))
m.eval()
torch.onnx.export(m, torch.rand(1, 16, 96), out, opset_version=13, input_names=["input"], output_names=[oname],
                  dynamo=False, dynamic_axes={"input": {0: "batch"}, oname: {0: "batch"}})
print("wrote", out)
