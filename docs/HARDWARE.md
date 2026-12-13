# Hardware

IrisRF itself is light: it runs on the same small computer as your AllStarLink node. The AI either runs in the
cloud (xAI, OpenAI, Anthropic) or on a separate, stronger machine on your LAN.

## The node computer

| | Recommended | Notes |
|---|---|---|
| Computer | **Raspberry Pi 4 (4 GB)** or **Raspberry Pi 5** | A Pi 3 runs ASL3, but the wake check gets slow. Any x86-64 mini PC works too. |
| Storage | **SSD over USB 3** (or NVMe on a Pi 5); else a 32 GB+ **A2** microSD from a known brand | Recordings and logs write constantly. Keep some free space: Docker image builds need ~1 GB. |
| Power | The **official Raspberry Pi power supply** | Under-voltage (a phone charger, a long thin cable) caused USB dropouts of the radio interface for us. `vcgencmd get_throttled` should print `0x0`. |
| Cooling | A case with a heatsink or fan | The wake model runs on two cores for half a second per transmission. |
| OS | ASL3 (Debian based), 64-bit | Docker runs IrisRF; Asterisk stays on the host. |

Measured on a Raspberry Pi 4 with `ncpu = 2`: the wake check takes about **0.5 s** for a 12 s window (one core is
~3x slower), and a cloud speech-to-speech answer (xAI) starts about **2.5 s** after the end of the question
(0.8 s waiting for the end of the transmission + 0.5 s wake check + the AI). Longer answers that need a web search
take a few seconds more: IrisRF says "Checking on that." after 2.5 s.

## Radio interface

Any interface ASL3 supports:

- **SA818 / SA868 module hats** with a built-in UHF or VHF transceiver, such as the SHARI family: compact, about
  0.5-1 W, good for a simplex "hotspot" node at home. Use the module's squelch and, if you can, a CTCSS tone so noise
  doesn't hold the receiver open (a node only transmits when its receiver is clear).
- **USB sound-card interfaces** (URI, RIM-lite, DINAH and similar CM108-based boards) with a **mobile radio**:
  more power, better receivers and filters, and full-duty-cycle transmitters for repeater or link use.

Set the audio levels carefully (ASL3's `simpleusb-tune-menu`): IrisRF's `tx_gain` (default 1.6, soft-limited)
raises speech loudness, but deviation is set at the interface.

## Antenna

- Simplex at home: a vertical (a J-pole, a ground plane, a small collinear) as high and clear as you can, with low
  loss coax. Indoor antennas work for a few kilometers.
- Keep the node antenna away from your own handheld when testing: a strong nearby signal can desense the module.
- With a crossband repeater or a link radio in the path, expect choppy receptions (a fluttering squelch splits a
  question into pieces); IrisRF joins pieces less than 0.8 s apart and the transcript rescue covers most of the rest.
- Mind the duty cycle of small modules for long answers: limit answer length (`max_reply_s`).

## Local models (no cloud)

A Raspberry Pi is too slow to run a useful language model and speech recognition at radio speed. Run them on a
separate computer on your LAN and point IrisRF's `pipeline` backend at it:

| Machine | Speech to text | Language model | Text to speech | Expect |
|---|---|---|---|---|
| Apple Silicon Mac (M1 or later, 16 GB+) | faster-whisper `small.en` (CPU) or an MLX Whisper server | Ollama or LM Studio, 7-8B models | Piper | ~2-4 s |
| PC with an NVIDIA GPU (8 GB+ VRAM) | faster-whisper `small.en`/`medium.en`, `device = "cuda"` | Ollama / llama.cpp / vLLM, 7-14B | Piper | ~1.5-3 s |
| Raspberry Pi 5 (8 GB) alone | faster-whisper `tiny.en`/`base.en`, int8 | a 1-3B model in Ollama | Piper (low or medium voices) | 5-15 s, short answers only |

These are rough expectations, not measurements: test with your own hardware. Use a model that supports tool
calling if you want the callsign lookup. Local models can't search the web, so the instructions tell the assistant
to say it has no live information.

## Network

The node needs internet access for cloud backends (outbound HTTPS/WSS only). Never expose the web page or the
Asterisk manager port to the internet: see [SECURITY.md](../SECURITY.md).
