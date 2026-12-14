# Training your own wake word

IrisRF uses an [openWakeWord](https://github.com/dscripka/openWakeWord) model to find the wake phrase on your node,
before anything is sent anywhere. **IrisRF does not ship a wake-word model.** openWakeWord's own pretrained models
(e.g. "hey jarvis") are licensed CC BY-NC-SA 4.0 (non-commercial, share-alike), so they are not distributed with
IrisRF and should not be published in images. Train your own: it takes a few hours on a recent computer, mostly
unattended. You can also start without a model (`[wake] model = ""`): every transmission is then transcribed and
the assistant's name in the transcript is the wake word (more API use, about a second slower).

## Choosing a phrase

- Two or three words, four or more syllables, with an unusual sound: "Hey Iris" or "Okay Iris" work better than a
  single short word.
- Avoid words that are common on the air: callsign phonetics, "over", "clear", names of regulars.
- The assistant's name must also be recognizable by speech-to-text, because the transcript confirms it
  (`[assistant] aliases` lists the spellings STT produces: test with `irisrf ask`).
- If you use a company's product name as the phrase (e.g. "Hey Grok"), that is your choice; IrisRF's defaults
  don't use any trademark.

## The method

The tools in `tools/wakeword` train from **synthetic speech only**, put through a simulated narrowband-FM channel:

1. **Text lists**: `make_texts.py "hey iris"` writes positives, near misses ("hey irene", "iris", "virus") and
   sound-alikes from the CMU Pronouncing Dictionary; `texts/make_ham.py` writes ham-radio chatter (callsigns,
   phonetics, procedure words) as negatives.
2. **Speech**: `gen_piper.py` speaks the lists with the
   [piper-sample-generator](https://github.com/rhasspy/piper-sample-generator) LibriTTS-R generator, mixing random
   pairs of its ~900 speakers (SLERP) with random speed and noise settings. Train and test use different speakers.
3. **Radio channel** (`channel.py`): optional room reverb, EQ and mic overdrive, a TX audio band-pass, FM hiss at
   5-30 dB SNR, an RX band-pass, 8 kHz with optional mu-law (as AllStar/Asterisk does), random level. Plus synthetic
   non-speech: courtesy beeps, CW IDs, DTMF, hum, squelch tails.
4. **Features** (`features.py`): openWakeWord's melspectrogram and embedding models turn every clip into 16x96
   feature windows; LibriSpeech (read English speech, CC BY 4.0) supplies hours of negative speech, both clean
   and through the channel.
5. **Training** (`train.py NAME`): openWakeWord's own `auto_train` with a small DNN head, targeting ~0.2 false
   accepts per hour on held-out LibriSpeech.
6. **Evaluation** (`eval.py model.onnx`): recall on held-out speakers, false accepts per hour (radio and clean),
   near-miss false-accept rate, ham-chatter false accepts.

## Steps

```sh
cd tools/wakeword
python -m venv venv && . venv/bin/activate
pip install piper-sample-generator openwakeword torch soundfile scipy pronouncing onnxruntime numpy
#   (openwakeword's training module also imports a few augmentation packages; train.py stubs them)
export WAKE_WORK=$PWD/work LIBRISPEECH=$PWD/work/LibriSpeech PIPER_GENERATOR=$PWD/work/en_US-libritts_r-medium.pt
mkdir -p work && cd work
#   the generator checkpoint (MIT code; trained on LibriTTS-R, CC BY 4.0):
curl -LO https://github.com/rhasspy/piper-sample-generator/releases/download/v2.0.0/en_US-libritts_r-medium.pt
curl -LO https://github.com/rhasspy/piper-sample-generator/releases/download/v2.0.0/en_US-libritts_r-medium.pt.json
#   LibriSpeech dev-clean and test-clean from https://www.openslr.org/12 (unpack into work/LibriSpeech)
cd ..
python make_texts.py "hey iris" work/texts
python texts/make_ham.py 1200 0 > work/texts/ham_train.txt
python texts/make_ham.py 600 1 > work/texts/ham_test.txt
python gen_piper.py work/data/raw/piper_pos_train 6000 train 800 11 @work/texts/positive.txt
python gen_piper.py work/data/raw/piper_pos_test  1000 test  800 12 @work/texts/positive.txt
python gen_piper.py work/data/raw/piper_adv_train 5000 train 800 13 @work/texts/adversarial.txt
python gen_piper.py work/data/raw/piper_adv_test   800 test  800 14 @work/texts/adversarial.txt
python gen_piper.py work/data/raw/piper_ham_train 3000 train 800 15 @work/texts/ham_train.txt
python gen_piper.py work/data/raw/piper_ham_test   800 test  800 16 @work/texts/ham_test.txt
python gen_piper.py work/data/raw/piper_adv2_train 4000 train 800 17 @work/texts/adv2_train.txt
python gen_piper.py work/data/raw/piper_adv2_test   500 test  800 18 @work/texts/adv2_test.txt
python features.py pos adv ham noise libri test adv2
python train.py hey_iris 64
python eval.py work/models/trained/hey_iris.onnx 0.3 0.5 0.7 0.9
python detect.py some_real_recording.wav --model work/models/trained/hey_iris.onnx --threshold 0.5
```

The data takes a few GB; generation is fastest on a GPU or Apple Silicon (MPS).

## Tuning on the air

Synthetic voices are not real voices through your radio. Start with a low threshold (0.2-0.5; the transcript
check keeps false wakes off the air), then look at the web page's **Wake scores** chart and **False triggers**
list for a few days. Every transmission logs its best score. Raise the threshold if you see many false triggers,
lower it if real calls score low (the transcript rescue still catches most misses). Keep the 80 ms stepping in
`irisrf/wake.py` as it is: bigger steps make openWakeWord skip frames and miss the phrase.

## Collecting real calls from the air

Turn on **wake capture** (`[capture] wake = true` or the switch on the web page) and IrisRF keeps each likely call
in `<data_dir>/wakecap/`, labelled by what happened next, with an `index.jsonl` row (score, where the phrase ends,
the transcript):

| label | meaning | use |
|---|---|---|
| `wake` | the model fired and the transcript has the wake phrase | positives through your real radio path |
| `missed` | the model did **not** fire, the transcript rescue caught the phrase | the most valuable positives |
| `false_wake` | the model fired, no wake phrase in the transcript | hard negatives |
| `near_miss` | scored at least `capture.wake_near` without firing | unknown: listen before using |
| `unverified` | fired but was never checked (off, rate limit, ...) | listen before using |

These are other people's voices: keep them on your station, and read [PRIVACY.md](PRIVACY.md) before you train a
model you will share. A few hundred real `wake` and `missed` clips mixed into the synthetic positives (and
`false_wake` into the negatives) make a model fit your repeater's audio much better.

## Licenses of what you train with

- Do **not** use macOS `say` voices (or other system voices) to make training data for a model you share: Apple's
  macOS license allows the system voices for personal, non-commercial use only and forbids use, recording or
  publishing them "in a profit, non-profit, public sharing or commercial context".
- Check each TTS voice's license (Piper voices differ; see each voice's MODEL_CARD) and each dataset's license.
- The resulting model is derived from the training data; if you publish it, say what it was trained on and
  include the required attributions (e.g. CC BY 4.0 for LibriTTS-R and LibriSpeech). See
  [LICENSE-AUDIT.md](LICENSE-AUDIT.md).
- Recordings of people from the air (wake capture) are not openly licensed data: fine for your own station's
  model, but get the speakers' consent before you publish a model trained on them.
