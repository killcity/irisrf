# Privacy: what IrisRF keeps, and your responsibilities

Amateur radio is public: anyone can listen, and transmissions have no expectation of privacy. That does not make
it fine to record, keep, publish or train AI models on other people's voices without thinking about it. IrisRF
keeps as little as it needs, keeps it on your station, and leaves anything more off until you turn it on.

This is a practical guide, not legal advice. Laws on recording and on personal data (voice can count as biometric
data in some places, e.g. under the EU GDPR or Illinois BIPA) differ by country and state.

## What is stored, and where

Everything lives in `data_dir` (the container's `/data`) and the node's archive directory on your own machine.
Nothing is uploaded anywhere except to the AI provider you chose, and only as described below.

| What | Where | Kept | Contains |
|---|---|---|---|
| The node's recordings of every keyup | node `archive_dir` | `node.keep_recordings_s` (15 min by default), then deleted | everyone's audio |
| Activity log | `activity.jsonl` | until you delete it (the page reads the last 5000 lines) | per transmission: time, length, wake score, outcome. **Words only for questions asked of the assistant** (what it heard and what it answered) |
| Requests | `feedback.jsonl` | until an admin deletes them (Requests tab) | what someone asked the assistant to note (a problem or a wish), in their words, their callsign if they gave it, and the time. At most 20 a day. `[feedback] enabled = false` turns it off |
| Callsign statistics | `calls.jsonl` | until you delete it | per transmission: time, length, callsigns heard. The transcript is thrown away at once |
| Net recap (**off** by default) | `recap.jsonl` (0600) | `recap.keep_hours` (24 h by default), pruned hourly | per transmission: time, the callsign that IDed, **the transcript** (for "Hey Iris, recap the net"; a recap sends the last hours of it to the text model) |
| Jammer watch (**off** by default) | `jam.jsonl`, `jam/` | until you delete them; the newest 60 clips | per flagged key-up: time, length, kind, courtesy tones, seconds of speech, and (with the `kraken` plugin) each receiver's bearing and a crossing point; and its audio (evidence of the interference) |
| Jammer watch fingerprints and marks | `jam-sigs.jsonl`, `jam/marked-*/` | until you delete them | a loudness outline (no audio) of each flagged key-up, to spot the same sound again; and, when an operator presses "Someone just got cut off", the last 3 minutes of recordings |
| Weather alerts, version | `alerts-seen.json`, `version.txt` | 7 days / one line | which NWS alerts were already read; the last version that ran |
| Answer audio | `history/` | the last 40 | the assistant's own answers |
| Settings, log | `settings.json`, `irisrf.log` | log rotates at 5 MB | settings include the station and licensee callsigns and the optional operator name; the log has questions and answers |
| Provider admin keys (optional) | `secrets/provider-keys.json` (file mode 0600, folder 0700) | until removed on the web page | the xAI management / OpenAI admin / Anthropic admin keys you entered for the usage meter |
| Demo capture (**off** by default) | `demo/` | until you delete it | question audio (a person's voice) + answer audio + text |
| Wake capture (**off** by default) | `wakecap/<label>/` + `index.jsonl` | `capture.wake_keep` clips per label | callers' voices saying (or nearly saying) the wake phrase |

## What leaves your station

- **Questions:** only a transmission in which the on-device wake model (or the transcript rescue) found the wake
  phrase is sent to the AI backend, as audio, and nothing is transmitted unless the backend's transcript confirms
  the phrase. In conversation mode, transmissions right after an answer are sent too.
- **The transcript rescue and callsign statistics** (`[tracker]`) send **every** transmission longer than
  `tracker.min_s` to the speech-to-text service you configured (or transcribe it locally with
  `stt = "faster_whisper"`). Set `[tracker] enabled = false` if you don't want that; use local STT if you want
  nothing to leave the station.
- **Callsign lookups** go to callook.info (public FCC data), one request per question.
- **Provider usage** (only once you enter an admin or management key on the web page): every
  `usage.refresh_min` minutes IrisRF asks that provider for the account's billing figures. Nothing about the
  station or its users is sent. The usage meter's own numbers (Stats tab) are counted locally from `activity.jsonl`.
- **Your station's callsign, licensee callsign and operator name** are part of the instructions sent with each
  question, so the assistant can say whose station it is when asked. Leave the name empty if you'd rather not.

Read your AI provider's data-retention terms: some keep requests for a while or use them for abuse monitoring.

## Captures: off by default, and why

Demo capture and wake capture record **other operators' voices**. They are useful (a demo video, a better wake
word for your repeater) and they are off unless you set `[capture] demo` / `wake` or flip them on the web page.

- **Keep captures private.** They stay on your station; the web page never serves them.
- **Ask before you share.** Don't publish a recording (a video, a dataset, a bug report) that has someone else's
  voice in it without their OK. Use your own exchanges for demos.
- **Training a wake word for your own station** with calls captured on your frequency is the intended use.
  **Publishing a model trained on other people's voices** (or giving it to others) is different: get the speakers'
  consent first, or train shared models only on openly licensed data (see [WAKEWORD.md](WAKEWORD.md)).
- Delete what you no longer need: `rm -r data/wakecap data/demo`.

## Saying callsigns on the air

The repeater_stats tool lets people ask "who's on the repeater most?". By default it gives only counts ("twelve
stations this week"). With `[stats] say_callsigns = true` it may name the most-heard callsigns and their talk time.
Callsigns are public identifiers that every station sends on the air, but being ranked out loud is not something
everyone expects: if you turn it on, tell your regulars, and turn it off if someone objects. The assistant never
quotes what anyone said or says who asked what.

## The web page

It shows questions and answers, playback of the assistant's answers and callsigns heard. It is password protected
and meant for your LAN only: never forward its port to the internet (see [SECURITY.md](../SECURITY.md)).

Provider admin keys entered on the page are written to `secrets/provider-keys.json` and never sent back: the page
only learns whether a key is set. Admin keys can see (and often change) a whole organization's billing and keys,
so prefer read-only keys where the provider offers them (xAI management keys can be limited to billing reads),
and remove them on the page when you no longer want the account figures. Back up and share your data directory
with this file in mind.
