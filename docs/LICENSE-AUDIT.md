# License audit

Audit date: 2026-12-13, updated 2026-12-14 (captures, repeater_stats, training data; web sign-in libraries for 0.1.9 to 0.1.14), for IrisRF 0.1.14. IrisRF's own code, docs and generated sounds are licensed **Apache-2.0**.
This page lists everything IrisRF depends on, ships, downloads or talks to, with its license or terms and whether
it is compatible with publishing IrisRF under Apache-2.0. It is a good-faith engineering review, not legal advice.
Items marked **(unverified)** could not be confirmed from a primary source.

## Summary

| Finding | Status |
|---|---|
| IrisRF source, docs, configs, tests | Apache-2.0, written for this project |
| Acknowledgement sounds | generated from formulas in `irisrf/sounds.py` (no samples, no third-party audio) |
| Logo and icons | project artwork; wordmark outlines from Inter (SIL OFL 1.1): attribution in NOTICE |
| Runtime Python dependencies (Docker image) | all permissive (MIT, BSD, Apache-2.0, PSF) or weak copyleft used unmodified (MPL-2.0): compatible |
| Optional faster-whisper stack | permissive; PyAV wheels bundle FFmpeg (LGPL): fine as a dynamically linked, unmodified dependency |
| Piper TTS (`piper-tts`) | **GPL-3.0-or-later**: never imported, never shipped; IrisRF runs it as a separate program the user installs |
| openWakeWord pretrained wake models (hey_jarvis, ...) | **CC BY-NC-SA 4.0: not shipped, not downloaded**, must not be put in published images |
| openWakeWord feature models (melspectrogram, embedding) | license **ambiguous (unverified)**: not shipped; downloaded on first run, SHA-256 pinned |
| The prototype's `hey_grok.onnx` wake model | **must not be published**: trained partly on macOS `say` voices (Apple license forbids), and uses the "Grok" name |
| Training tools in `tools/wakeword` | Apache-2.0 (ours), adapted from openWakeWord's approach; they download nothing on their own |
| A "Hey Iris" wake model | **not shipped yet.** The owner's models are trained only on LibriTTS-R generator clips and LibriSpeech (both CC BY 4.0), no system voices: shippable with attribution once the feature-model license (below) is confirmed |
| Wake / demo captures (recordings from the air) | off by default; other operators' voices, **not** openly licensed: never in the repository or a published model without the speakers' consent ([PRIVACY.md](PRIVACY.md)) |
| External APIs (xAI, OpenAI, Anthropic, callook.info) | used at the operator's choice under the operator's own account and terms |
| "Grok" trademark | not used in the project name, defaults or package; README states no affiliation |

**Nothing blocks publishing the repository as it is**, provided the wake-word model of the prototype stays private
and no model files are added. Recommendation for the wake word: publish **no** model at first and document
train-your-own (done: [WAKEWORD.md](WAKEWORD.md)); later, retrain "Hey Iris" from piper-sample-generator
(LibriTTS-R, CC BY 4.0) and LibriSpeech (CC BY 4.0) data only, without any `say` or other system-voice data, and
publish it with those attributions, once the feature-model license question below is settled.

## 1. Python packages

### Core and the default Docker image (`wake`, `realtime`, `access`, `passkey`, `users` extras)

Resolved by installing exactly what the image installs (`python 3.13`, `pip install ".[wake,realtime,access,passkey,users]"`
+ `openwakeword --no-deps`), 2026-12-14:

| Package | Version | License | Shipped in image | Compatible |
|---|---|---|---|---|
| numpy | 2.5.x | BSD-3-Clause (+ 0BSD, MIT, Zlib, CC0 parts; wheels bundle OpenBLAS (BSD) and the GCC runtime (GPL with the GCC Runtime Library Exception)) | yes | yes |
| onnxruntime | 1.32.x | MIT (bundles third-party notices in the wheel) | yes | yes |
| flatbuffers | 26.x | Apache-2.0 | yes | yes |
| protobuf | 7.x | BSD-3-Clause | yes | yes |
| packaging | 26.x | Apache-2.0 OR BSD-2-Clause | yes | yes |
| openwakeword | 0.6.0 | Apache-2.0 (code) | yes (code only) | yes |
| tqdm | 4.x | MPL-2.0 AND MIT | yes | yes (MPL-2.0 is file-level copyleft; used unmodified) |
| requests | 2.x | Apache-2.0 | yes | yes |
| charset-normalizer | 3.x | MIT | yes | yes |
| idna | 3.x | BSD-3-Clause | yes | yes |
| urllib3 | 2.x | MIT | yes | yes |
| certifi | 2026.x | MPL-2.0 | yes | yes (unmodified) |
| websockets | 17.x | BSD-3-Clause | yes | yes |
| cryptography (`access`, `passkey`) | 51.x | Apache-2.0 OR BSD-3-Clause (wheels bundle OpenSSL 3, Apache-2.0) | yes | yes |
| cffi | 2.x | MIT-0 | yes | yes |
| pycparser | 3.x | BSD-3-Clause | yes | yes |
| webauthn (py_webauthn, `passkey`) | 3.x | BSD-3-Clause | yes | yes |
| cbor2 | 6.x | MIT | yes | yes |
| pyOpenSSL | 26.x | Apache-2.0 | yes | yes |
| pyasn1, pyasn1-modules | 0.6.x, 0.4.x | BSD-2-Clause | yes | yes |
| segno (`users`) | 1.6.x | BSD-3-Clause | yes | yes |

All are permissive (or MPL-2.0 used unmodified). pip keeps each package's license files in its `.dist-info` folder
inside the image, which carries the attribution the BSD, MIT and Apache licenses ask for; IrisRF's repository
vendors none of them. The sign-in code (TOTP, sessions, lockout) is IrisRF's own, on the standard library; passkey
signatures and Cloudflare Access tokens are checked by these libraries, never by home-made crypto.

openwakeword's declared dependencies (scikit-learn, scipy, tflite-runtime, ...) are deliberately not installed
(`--no-deps`); IrisRF stubs the sklearn/scipy imports it doesn't use.

### Optional

| Package | License | Notes |
|---|---|---|
| faster-whisper (`whisper` extra) | MIT | |
| ctranslate2 | MIT | |
| tokenizers | Apache-2.0 | |
| huggingface-hub, hf-xet | Apache-2.0 | downloads Whisper models on first use |
| av (PyAV) | BSD-3-Clause | wheels bundle FFmpeg libraries (LGPL-2.1+ build) (unverified for every platform); dynamically linked and unmodified: compatible |
| filelock (MIT), fsspec (BSD-3), PyYAML (MIT), typing-extensions (PSF-2.0), anyio (MIT), h11 (MIT), click (BSD-3) | as listed | transitive |
| piper-tts | **GPL-3.0-or-later** ([OHF-Voice/piper1-gpl](https://github.com/OHF-Voice/piper1-gpl)); includes espeak-ng (GPL-3.0) | **Not a dependency.** IrisRF calls the `piper` program with `subprocess` (separate process, text in, WAV out), never imports it, and the Docker image doesn't contain it. Whoever distributes a bundle that includes Piper must follow the GPL for it. |

### Development and training only (not shipped)

pytest (MIT), ruff (MIT), pronouncing (MIT; uses the CMU Pronouncing Dictionary, BSD-2-Clause-style),
torch (BSD-3), soundfile (BSD-3; libsndfile LGPL-2.1), scipy (BSD-3), piper-sample-generator (MIT).

## 2. Models and data

| Item | License | IrisRF |
|---|---|---|
| openWakeWord pretrained wake models (hey_jarvis, alexa, hey_mycroft, ...) | **CC BY-NC-SA 4.0** ("due to the inclusion of datasets with unknown or restrictive licensing", openWakeWord README and Hugging Face model card) | Not shipped and never downloaded by IrisRF (we do not call `openwakeword.utils.download_models()`, which would fetch them). Non-commercial + share-alike is incompatible with distributing under Apache-2.0. |
| openWakeWord `melspectrogram.onnx` | **not stated** (unverified). An ONNX export of torchaudio-style mel-spectrogram math with fixed parameters (no training data involved). | Not shipped. Fetched on first run from the openWakeWord v0.5.1 GitHub release into `<data_dir>/models`, SHA-256 pinned. |
| openWakeWord `embedding_model.onnx` | **ambiguous** (unverified). The README says it re-implements Google's `speech_embedding` TFHub model, published by Google under Apache-2.0; the model card's blanket CC BY-NC-SA statement says "all of these pre-trained models" without naming the feature models. Third-party projects redistribute it as Apache-2.0. | Not shipped; fetched on first run like the above. **Action for the owner:** ask upstream (an issue on github.com/dscripka/openWakeWord) to confirm the license of the two feature models before bundling them anywhere or publishing a trained model as fully open. |
| The prototype's `hey_grok.onnx` | trained on (a) piper-sample-generator LibriTTS-R voices (CC BY 4.0 data, MIT code), (b) **macOS `say` voices**, (c) LibriSpeech (CC BY 4.0) negatives | **Must not be published.** Apple's macOS license (Sequoia SLA §2F "Voices") allows the System Voices only "(1) while running the Apple Software and (2) to create your own original content and projects for your personal, non-commercial use" and forbids "the use, reproduction, display, performance, recording, publishing or redistribution of any of the System Voices in a profit, non-profit, public sharing or commercial context". A model trained on recordings of them and then shared is a public-sharing use. It also embeds the "Grok" trademark as its phrase. Keep it private, or retrain without `say` data (and preferably with a neutral phrase). |
| piper-sample-generator LibriTTS-R generator (`en_US-libritts_r-medium.pt`) | code MIT; trained on **LibriTTS-R, CC BY 4.0** (Piper voice model card: "Dataset: LibriTTS-R ... License: CC BY 4.0") | Not shipped; downloaded by the user for training. A model trained on its output should credit LibriTTS-R (CC BY 4.0). |
| LibriSpeech (openslr.org/12: dev/test-clean, train-clean-100/360) | CC BY 4.0 | Not shipped; downloaded by the user for training negatives. Credit if you publish a model trained with it. The prototype's sentence list extracted from it (`libri_dev_sentences.txt`) is not included. |
| Recordings captured from the air (`[capture]`) | none: other people's voices (see [PRIVACY.md](PRIVACY.md)) | off by default; kept on the station; `.gitignore` covers the data directory. Fine for training the operator's own model; publishing a model trained on them needs the speakers' consent |
| A future published "Hey Iris" model | would be derived from LibriTTS-R and LibriSpeech (CC BY 4.0) | **Decision for the owner:** publish (with CC BY 4.0 attribution for both datasets, and the training recipe) only after the openWakeWord feature-model question above is answered, and only from synthetic + openly licensed data (no captured recordings, no `say` voices) |
| CMU Pronouncing Dictionary | BSD-2-Clause-style | used at training time via `pronouncing`; nothing shipped |
| Whisper models for faster-whisper (e.g. Systran/faster-whisper-base.en) | MIT (converted from OpenAI Whisper, MIT) | downloaded by faster-whisper on first use; not shipped |
| Piper voices | **vary per voice** (see each voice's MODEL_CARD; e.g. libritts_r: CC BY 4.0; some voices have research-only or unclear dataset terms) | not shipped; the user picks and checks a voice |
| Silero VAD (inside faster-whisper) | MIT | not used by IrisRF (vad_filter off), comes with faster-whisper |

## 3. Docker base image

`python:3.13-slim` (Docker Official Image): CPython under the PSF License; Debian packages under their own licenses
(many GPL/LGPL), included as an aggregate. Publishing the image is normal practice; Debian's sources are publicly
available for the GPL packages (the Docker Official Images program documents this). The image adds only the
packages in section 1.

## 4. External services

IrisRF talks to these only if the operator configures them, with the operator's own account:

| Service | Terms to read | Notes |
|---|---|---|
| xAI API (voice agent, STT, TTS) | xAI Terms of Service and Acceptable Use Policy | The operator is responsible for what is transmitted. Not verified in detail here. |
| OpenAI API (Realtime, transcriptions, speech) | OpenAI Terms and Usage Policies | OpenAI's speech docs require telling listeners that a TTS voice is AI-generated (unverified wording): announce the station as an automated AI assistant. |
| Anthropic API (Messages) | Anthropic Commercial Terms and Usage Policy | |
| OpenAI-compatible servers (Ollama, LM Studio, llama.cpp, vLLM, OpenRouter) | the server's and the model's license | local model weights have their own licenses (e.g. Llama community license) |
| callook.info | **no published terms found** (unverified); data from the FCC ULS database | FCC ULS license data is public record (US government works are not copyrighted). IrisRF sends a plain User-Agent, makes one request per lookup and strips address/ZIP/coordinates/grid before use. Be polite: don't change it into bulk lookups. |
| GitHub (openWakeWord release download) | GitHub Terms | two files, once, pinned by checksum |

## 5. Trademarks

- **Grok** is a trademark of xAI. IrisRF's name, package, defaults and logo do not use it; the README says IrisRF
  is not affiliated with xAI. Users may configure "Hey Grok" as their own wake phrase; the docs show it only as a
  configuration example for xAI's backend.
- AllStarLink, OpenAI, Anthropic, Claude, Gemini, Google, Apple, macOS, Raspberry Pi, DVSI/AMBE, BrandMeister,
  SHARI and other names are trademarks of their owners and are used only to describe compatibility.
- "IrisRF" itself was not searched in trademark databases (unverified): the owner may want to do a quick search.

## 6. Things checked in the repository

- No API keys, passwords, personal names, addresses, the prototype's callsign, node number, town or LAN addresses
  (checked with grep before the first commit and again on 2026-12-14 over the tree and the whole git history; the
  only person-like names are the fictional "Pat Example").
- No recordings from the air: `data/`, `recordings/`, `rx/`, `play/` and `*.jsonl` are in `.gitignore`.
- No model files (`.onnx`, `.pt`, `.tflite`) are committed (`.gitignore` blocks them).
- No audio from third parties: the WAVs in `sounds/` are generated by `tools/make_sounds.py`.
- The web page loads no external fonts, scripts or images.

## 7. Not verified

- The license of openWakeWord's `melspectrogram.onnx` and `embedding_model.onnx` (see section 2).
- The exact FFmpeg build configuration inside PyAV wheels on every platform.
- The current wording of xAI's, OpenAI's and Anthropic's terms as they apply to automated radio use.
- callook.info's terms of use (none found).
- A trademark search for "IrisRF".
