# Roadmap

Planned, **not implemented**. Ideas and help are welcome (see [CONTRIBUTING.md](../CONTRIBUTING.md)).

## Digital modes

### 1. DMR, YSF, D-STAR, P25 and NXDN through a DVSwitch bridge

[DVSwitch](https://dvswitch.groups.io/) (Analog_Bridge + MMDVM_Bridge) can connect an AllStar node to digital
networks. With such a bridge on the node, IrisRF hears digital users as ordinary node audio and answers through the
same path, with **no changes to IrisRF**. What we plan: a tested setup guide and example configs.

Things to know first:

- These modes use DVSI's proprietary **AMBE+2** voice codec. The clean way to transcode is a **DVSI hardware
  vocoder** (ThumbDV / DV3000 USB dongle, or an AMBE chip on the board). Software emulation of the codec (e.g. the
  md380-emu approach) is a licensing gray area: IrisRF will not document or ship it.
- Networks have rules. BrandMeister and others have policies on bots, bridges and automated stations on public
  talkgroups. Use a **private talkgroup** or **your own hotspot / reflector**, or get permission from the network
  first. The Part 97 points in [PART97.md](PART97.md) apply on every mode.

### 2. M17 as the first native digital target

[M17](https://m17project.org/) is an open digital voice mode using the open **Codec 2**, with no codec licensing
issues. A native M17 path (receive, transcribe, answer, transmit with the station's callsign in the M17 header) is
the first digital mode we plan to support directly.

## Other ideas

- Gemini Live backend (outline in `irisrf/backends/gemini_live.py`), more TTS engines (ElevenLabs, Kokoro).
- A DTMF command to switch the assistant on and off from a radio.
- Optional rule: the caller gives a callsign in the question before the assistant answers (checked, logged, never
  looked up or repeated on the air).
- A retrained, openly licensed default wake-word model for "Hey Iris" (synthetic data with documented licenses).
