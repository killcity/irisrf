<p align="center"><img src="docs/images/irisrf-mascot.svg" alt="Iris, the IrisRF bot, holding a handheld radio" width="150"></p>
<p align="center"><picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/irisrf-logo-dark.svg">
  <img src="docs/images/irisrf-logo-light.svg" alt="IrisRF" width="360">
</picture></p>

# IrisRF

**A voice assistant for amateur radio.** IrisRF runs next to an [AllStarLink](https://www.allstarlink.org/)
(ASL3 / app_rpt) node. Call it on the air ("Hey Iris, what's the weather tonight?") and it answers on the
frequency, followed by your station ID.

<p align="center"><a href="https://github.com/killcity/irisrf">github.com/killcity/irisrf</a> · Apache-2.0 ·
<a href="#proper-use">Proper use</a> · <a href="docs/PRIVACY.md">Privacy</a></p>

<p align="center"><a href="https://youtu.be/quSt6EN5YAM"><img src="docs/images/irisrf-video-thumb-1280x720.jpg" alt="Watch the IrisRF demo on YouTube: a real exchange with Iris on the air" width="640"></a><br>
<a href="https://youtu.be/quSt6EN5YAM">▶ Watch the demo on YouTube</a>: a real exchange with Iris on the air</p>

IrisRF is a hobby project. It is not affiliated with or endorsed by AllStarLink, xAI, OpenAI, Anthropic, Google or
any other company named here. "Grok" is a trademark of xAI; IrisRF can use xAI's API, but the project is not
an xAI product.

> **You are the control operator.** Everything IrisRF transmits goes out under your callsign and your license.
> Read [docs/PART97.md](docs/PART97.md) before you put it on the air, and get the trustee's permission before you
> use it on a repeater you don't own.

## How it works

1. The node records every transmission it receives (app_rpt `archivedir`: one WAV per keyup and a daily event log).
2. IrisRF joins receptions less than 0.8 s apart (a fluttery signal splits one question into pieces) and checks
   them for the wake phrase **on the device** with an [openWakeWord](https://github.com/dscripka/openWakeWord)
   model (the first and last 12 s of long transmissions). Nothing leaves your station unless the phrase is there.
3. The transmission goes to the AI backend you chose. Nothing is transmitted unless the backend's transcript
   contains the assistant's name: the on-device model alone can be fooled, the transcript is the confirmation.
4. Then a short chirp, silent "hold" clips that keep the node keyed, "Checking on that." if the answer takes longer
   than 2.5 s, and the answer, followed by your callsign in voice or CW. It is played through the Asterisk manager
   interface (`rpt localplay`).

## Features

- On-device wake word (openWakeWord, ONNX runtime), with a **transcript rescue**: every transmission is also
  transcribed in the background, so a call the wake model misses is still answered (once, never twice).
- **Pluggable AI backends**: xAI Grok voice and OpenAI Realtime (speech to speech), or a pipeline of
  speech-to-text (xAI, OpenAI, local faster-whisper), any OpenAI-compatible LLM (OpenAI, OpenRouter, Ollama,
  LM Studio, llama.cpp, vLLM) or Anthropic, and text-to-speech (xAI, OpenAI, local Piper). Fully local works.
- Part 97 safeguards: hardened instructions plus code filters on the question and the answer (profanity,
  "repeat after me", jailbreaks, web addresses, phone numbers), rate limit with a spoken notice, maximum answer
  length cut at a pause, station ID after every answer. See [docs/PART97.md](docs/PART97.md).
- US callsign lookup (FCC data via callook.info), cut down in code to name, class, town, state and expiry.
- Follow-up questions within 5 minutes share context; optional conversation mode (ends with "Goodbye, Iris");
  "Iris, go to sleep" ends it silently.
- **Repeater stats on the air**: "Hey Iris, when is the repeater busiest?", "what do people ask you about?";
  naming the most-heard callsigns is opt-in (`[stats] say_callsigns`).
- **On-air hours** (07:00 to 22:00 every day by default; days and time windows, overnight works): outside them
  it doesn't answer (wake word, follow-ups, transcript rescues) and doesn't introduce itself.
- **Self-introductions** inside the on-air hours, only when the frequency has been quiet, with your own greeting;
  or play one now from the web page (any time, but it still waits for a quiet moment).
- A generous **rate limit** by default (15 answers per 10 minutes, at least 15 s apart), so callers rarely meet it.
- **Station settings** on the web page: station callsign (spoken ID, "stroke" for a /suffix, or Morse at 22 wpm,
  750 Hz, made for the new callsign), licensee / control operator and an optional name, which the assistant can
  give when asked whose station it is.
- **Usage meter**: answers, calls to the AI, audio sent and received, speech-to-text minutes, tool calls and
  tokens (when the backend reports them) for today, 7 days and this month. Optionally the provider account's own
  figures (xAI: percent of the monthly spending limit; OpenAI and Anthropic: this month's cost) with an admin key
  you enter on the web page; keys stay in a private file on the station.
- **Several wake words** side by side, each with its own threshold, and a **rename** mode: the old name keeps
  working for a while and callers get a one-line reminder of the new one.
- Optional, private **captures** (off by default): demo exchanges, and real wake word calls from the air, labelled
  automatically (wake, missed, false wake, near miss) for training a better model for your station.
- A password-protected web page: live status and on/off switch, recent questions with playback, frequency
  activity, response times, wake-score histogram, topics, outcomes, false triggers, callsigns heard (private),
  chirp sound picker, announcements, usage, station, on-air hours and live settings. The assistant's name and
  wake phrase come from your config everywhere on the page.
- Docker image for linux/arm64 (Raspberry Pi) and linux/amd64.

## Screenshots

The web page, on a phone and on a desktop (made-up data from `irisrf demo`; regenerate with `python tools/screenshots.py`):

<p align="center">
  <img src="docs/images/screenshots/phone-live-dark.png" alt="Live: recent questions and answers" width="24%">
  <img src="docs/images/screenshots/phone-stats-light.png" alt="Stats: questions, response time, wake scores" width="24%">
  <img src="docs/images/screenshots/phone-repeater-dark.png" alt="Repeater: activity and callsigns heard" width="24%">
  <img src="docs/images/screenshots/phone-announce-dark.png" alt="Announcements: self-introduction wording, inside the on-air hours" width="24%">
</p>

<p align="center"><img src="docs/images/screenshots/desktop-stats-dark.png" alt="Stats on a desktop, with the usage meter" width="90%"></p>

## Proper use

IrisRF puts an AI model's words on the air under **your** callsign. Before you switch it on:

- **You are the control operator** (§97.7, §97.103): be able to hear the frequency and stop it at once (web page
  switch, an `OFF` file in the data directory, or stopping the container). Don't leave it answering unattended;
  automatic control is narrow (§97.109(d)).
- **Get the trustee's OK** before you put it on a repeater you don't own, and follow that repeater's rules.
- **Identify**: IrisRF sends your callsign (voice or CW) after every answer; keep the node's own ID if the node
  transmits anything else.
- **No music, no business, no codes, nothing obscene or indecent** (§97.113): the instructions and the code
  filters back you up, but you are still responsible for what goes out.
- **Tell people it's automated.** Self-introductions do this; some providers' terms require that listeners know a
  voice is AI-generated.
- **Respect privacy**: captures are off by default; read [docs/PRIVACY.md](docs/PRIVACY.md) before turning them on,
  sharing a recording, or naming callsigns on the air.

Details: [docs/PART97.md](docs/PART97.md). It is not legal advice, and other countries have different rules.

## Try the web page (no radio, no keys)

```sh
pip install .
irisrf demo            # http://localhost:8090/ with made-up sample data
```

## Quick start (Docker, next to an ASL3 node)

1. **Configure the node** (see [AllStar node configuration](#allstar-node-configuration)).
2. **Get a wake-word model.** IrisRF does not ship one: train your own in an evening with the tools in
   `tools/wakeword` ([docs/WAKEWORD.md](docs/WAKEWORD.md)), or run without one (`[wake] model = ""`, every
   transmission is transcribed and the name in the transcript is the wake word; costs more and is ~1 s slower).
3. **Configure IrisRF:**
   ```sh
   mkdir -p config secrets data
   cp config.example.toml config/config.toml      # set callsign, node number, backend ...
   printf '%s' 'the-ami-secret'   > secrets/ami_secret
   printf '%s' 'a-web-password'   > secrets/web_password
   printf '%s' 'your-api-key'     > secrets/xai_key   # for the backend you use
   chmod 600 secrets/*
   ```
4. **Run it:** edit `docker-compose.yml` (image name, paths, time zone), then `docker compose up -d` and
   `docker compose logs -f`. The web page is on port 8090.

Without Docker: `pip install ".[wake,realtime]" && pip install --no-deps openwakeword==0.6.0`, then
`irisrf run -c config.toml`.

Handy commands: `irisrf wake recording.wav` (where is the wake phrase?), `irisrf ask question.wav` (ask the
backend, save the answer, no radio), `irisrf sounds` (write the chirps as WAV files). A file named `OFF` in the
data directory, or the switch on the web page, stops all answers.

## AllStar node configuration

IrisRF reads the node's recordings and plays clips through the Asterisk manager interface. In the examples the
node is `1999` and the directories are `/irisrf/rx` and `/irisrf/play` on the node's machine (if Asterisk runs in
a container, mount them there too, at the same paths).

**rpt.conf**, in your node's stanza:

```ini
[1999]
archivedir = /irisrf/rx            ; record every keyup: /irisrf/rx/1999/<time>.wav + a daily .txt log
archiveformat = wav                ; IrisRF reads WAV
archivedatefmt = %Y%m%d%H%M%S%2q   ; hundredths of a second: with whole seconds, two receptions in the
                                   ; same second overwrite each other's files
duplex = 1                         ; with duplex = 0, localplay is blocked and answers are never transmitted
hangtime = 0                       ; the node transmits only for answers and IDs: no hang time ...
althangtime = 0
nounkeyct = 1                      ; ... and no courtesy tone after each reception
;unlinkedct = ct2                  ; (comment it out for the same reason)
holdofftelem = 1                   ; answers wait until the receiver is clear (it once talked over a repeater ID)
```

and in the `[wait-times]` stanza your node uses:

```ini
telemwait = 400                    ; default 2000 ms: the node keyed up and sat 2 s silent before every clip
```

If IrisRF IDs by voice or CW after every answer and the node transmits nothing else, you can silence the node's
own ID: `idrecording = /irisrf/play/silence` (IrisRF writes `silence.wav`, 50 ms of silence). **If the node also
passes other audio (e.g. linked to the AllStar network), keep the node's normal ID** (`idtime`, `politeid`).

**manager.conf**: a user for IrisRF only, from 127.0.0.1, with command rights:

```ini
[general]
enabled = yes
bindaddr = 127.0.0.1
port = 5038

[irisrf]
secret = (a long random string; also in secrets/ami_secret)
deny = 0.0.0.0/0.0.0.0
permit = 127.0.0.1/255.255.255.255
read = command
write = command
```

Reload Asterisk (`asterisk -rx "module reload"`, or restart the node) when nobody is transmitting.

## Backends

Pick one with `[backend] type`. Full examples in [docs/BACKENDS.md](docs/BACKENDS.md).

| type | what | keys | notes |
|---|---|---|---|
| `xai_realtime` | xAI Grok voice agent, speech to speech | `XAI_API_KEY` | fastest (~2.5 s), built-in web search |
| `openai_realtime` | OpenAI Realtime (`gpt-realtime`) | `OPENAI_API_KEY` | no built-in web search |
| `pipeline` | STT → LLM → TTS | per part | local: faster-whisper + Ollama + Piper |
| `gemini_live` | Google Gemini Live | | not implemented yet (outline in the code) |

```toml
# fully local: faster-whisper + Ollama + Piper (run them on a PC/Mac on your LAN for speed)
[backend]
type = "pipeline"
voice = "amy"
[backend.stt]
provider = "faster_whisper"
model = "base.en"
[backend.llm]
provider = "openai_compat"
base_url = "http://192.0.2.10:11434/v1"
model = "llama3.1:8b"
[backend.tts]
provider = "piper"
voices = { amy = "/config/piper/en_US-amy-medium.onnx" }
```

## Hardware

A Raspberry Pi 4 (4 GB) or Pi 5 with an SSD (or a good A2 SD card), the official power supply, and an AllStar
radio interface (an SA818 hat such as SHARI, or a URI / RIM-lite / DINAH with a mobile radio). Measured on a Pi 4:
wake check ~0.5 s, cloud answer ~2.5 s. For local models use a separate PC or Mac. See
[docs/HARDWARE.md](docs/HARDWARE.md).

## Roadmap

- **Digital modes** through a DVSwitch bridge, then native **M17**: see [docs/ROADMAP.md](docs/ROADMAP.md).
- Gemini Live backend, more TTS engines, a DTMF on/off switch, optional "say your callsign first" rule.

## Documentation

[Part 97 and operator responsibility](docs/PART97.md) ·
[Backends](docs/BACKENDS.md) ·
[Hardware](docs/HARDWARE.md) ·
[Training a wake word](docs/WAKEWORD.md) ·
[Privacy](docs/PRIVACY.md) ·
[Roadmap](docs/ROADMAP.md) ·
[Security](SECURITY.md) ·
[Contributing](CONTRIBUTING.md) ·
[License audit](docs/LICENSE-AUDIT.md) ·
[Third-party notices](THIRD-PARTY-NOTICES.md)

## License

IrisRF's code, docs, sounds and artwork are licensed under the **Apache License 2.0**: see [LICENSE](LICENSE) and
[NOTICE](NOTICE) (the logo's wordmark uses outlines of the Inter typeface, SIL OFL 1.1).

- Third-party components keep their own licenses: [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
- What IrisRF ships, downloads or talks to, and why each is compatible: [docs/LICENSE-AUDIT.md](docs/LICENSE-AUDIT.md).
- **No wake word model is included.** openWakeWord's pretrained models are CC BY-NC-SA 4.0 and are never
  downloaded; train your own ([docs/WAKEWORD.md](docs/WAKEWORD.md)) and check the licenses of the voices and
  datasets you train with. Piper (GPL-3.0) is run as a separate program, never bundled.
- The AI services you connect are used under your own account and their terms.
- Contributions are accepted under the same license (Apache-2.0, section 5): see [CONTRIBUTING.md](CONTRIBUTING.md).
