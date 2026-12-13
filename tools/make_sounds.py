#!/usr/bin/env python3
"""Regenerate the acknowledgement sounds into sounds/ (8 kHz, 16-bit mono WAV) for previewing.

The formulas live in irisrf/sounds.py; IrisRF writes the same files into the node's play directory by itself.
    python tools/make_sounds.py [OUTDIR]
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from irisrf import sounds  # noqa: E402
from irisrf.audio import write_wav  # noqa: E402


def main() -> None:
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sounds")
    os.makedirs(out, exist_ok=True)
    for sid, name, desc in sounds.SOUNDS:
        x = sounds.make(sid)
        write_wav(os.path.join(out, f"ack_{sid}.wav"), x)
        print(f"ack_{sid}.wav  {len(x) / 8000:.2f}s  {name}: {desc}")


if __name__ == "__main__":
    main()
