# Wake-word training tools

Scripts to train your own openWakeWord model for IrisRF from **synthetic speech only**, run through a simulated
narrowband-FM radio channel. The full guide is in [docs/WAKEWORD.md](../../docs/WAKEWORD.md).

| Script | What it does |
|---|---|
| `make_texts.py "hey iris"` | positive phrases, near misses, CMU-dictionary sound-alikes |
| `texts/make_ham.py N SEED` | ham-radio chatter negatives (callsigns, phonetics, procedure words) |
| `gen_piper.py` | speaks text lists with the piper-sample-generator LibriTTS-R generator (mixed speakers) |
| `channel.py` | the radio channel: reverb, EQ, TX/RX band-pass, FM hiss, 8 kHz, mu-law |
| `features.py` | channel + openWakeWord embeddings for every clip (and LibriSpeech negatives) |
| `train.py NAME` | trains the classifier with openWakeWord's `auto_train` |
| `export.py NAME DIM` | re-exports a trained state dict to ONNX |
| `eval.py model.onnx` | recall and false accepts per hour on held-out data |
| `detect.py file.wav --model m.onnx` | runs a model over a recording |

Everything generated goes into `work/` (or `$WAKE_WORK`); set `$LIBRISPEECH` to your LibriSpeech folder and
`$PIPER_GENERATOR` to the generator checkpoint.

Only use voices and datasets whose licenses allow training and redistributing a model. Do **not** use the macOS
`say` voices: Apple's macOS license allows the system voices only for personal, non-commercial use and forbids
use or publishing in a public sharing context. See [docs/LICENSE-AUDIT.md](../../docs/LICENSE-AUDIT.md).
