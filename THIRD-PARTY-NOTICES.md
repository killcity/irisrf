# Third-party notices

IrisRF is licensed under the Apache License 2.0. It uses the third-party components below, which keep their own
licenses. The Docker image contains the "image" components; the others are optional or used only for development
or training. Full analysis: [docs/LICENSE-AUDIT.md](docs/LICENSE-AUDIT.md).

## In the Docker image

| Component | License | Project |
|---|---|---|
| Python (python:3.13-slim base image) | PSF License; Debian packages under their own licenses | https://hub.docker.com/_/python |
| numpy | BSD-3-Clause (and bundled 0BSD, MIT, Zlib, CC0, OpenBLAS BSD, GCC runtime with exception) | https://numpy.org |
| onnxruntime | MIT | https://github.com/microsoft/onnxruntime |
| flatbuffers | Apache-2.0 | https://github.com/google/flatbuffers |
| protobuf | BSD-3-Clause | https://github.com/protocolbuffers/protobuf |
| packaging | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging |
| openWakeWord (code) | Apache-2.0 | https://github.com/dscripka/openWakeWord |
| websockets | BSD-3-Clause | https://github.com/python-websockets/websockets |
| tqdm | MPL-2.0 AND MIT | https://github.com/tqdm/tqdm |
| requests | Apache-2.0 | https://github.com/psf/requests |
| charset-normalizer | MIT | https://github.com/jawah/charset_normalizer |
| idna | BSD-3-Clause | https://github.com/kjd/idna |
| urllib3 | MIT | https://github.com/urllib3/urllib3 |
| certifi | MPL-2.0 | https://github.com/certifi/python-certifi |
| sgp4 | MIT | https://github.com/brandon-rhodes/python-sgp4 |

MPL-2.0 source code for tqdm and certifi is available from the projects above; IrisRF does not modify it.

## Downloaded at run time (not shipped)

| Component | License | Notes |
|---|---|---|
| openWakeWord `melspectrogram.onnx`, `embedding_model.onnx` (v0.5.1 release) | not clearly stated upstream; the embedding model re-implements Google's speech_embedding (Apache-2.0) | fetched once into the data directory, checksum-pinned |
| Whisper models for faster-whisper | MIT | only with the `whisper` extra |

## Optional (installed by the user)

| Component | License |
|---|---|
| faster-whisper, ctranslate2 | MIT |
| PyAV (bundles FFmpeg libraries) | BSD-3-Clause (FFmpeg: LGPL-2.1+) |
| tokenizers, huggingface-hub, hf-xet | Apache-2.0 |
| Piper (`piper-tts`, run as a separate program) | GPL-3.0-or-later (includes espeak-ng, GPL-3.0) |
| Piper voices | per voice: see each voice's MODEL_CARD |

## Artwork

| Component | License |
|---|---|
| Inter typeface (outlines in the IrisRF wordmark) | SIL Open Font License 1.1, Copyright 2020 The Inter Project Authors: [docs/images/FONT-LICENSE-Inter-OFL.txt](docs/images/FONT-LICENSE-Inter-OFL.txt) |

## Wake-word training (tools/wakeword, not shipped)

| Component | License |
|---|---|
| piper-sample-generator | MIT |
| LibriTTS-R generator checkpoint (trained on LibriTTS-R) | LibriTTS-R: CC BY 4.0 |
| LibriSpeech | CC BY 4.0 |
| CMU Pronouncing Dictionary (via `pronouncing`, MIT) | BSD-2-Clause-style |
| PyTorch, SciPy, soundfile | BSD-3-Clause (libsndfile: LGPL-2.1) |
