# IrisRF and the amateur rules (FCC Part 97)

**Disclaimer.** This page explains how IrisRF was designed with the US amateur rules (47 CFR Part 97) in mind. It is
not legal advice, it may be incomplete or out of date, and other countries have different rules. **The licensee and
the control operator are responsible for every transmission**, including everything an AI model says through
IrisRF. If you are not sure something is allowed, don't put it on the air. Read the current rules at
[ecfr.gov (47 CFR Part 97)](https://www.ecfr.gov/current/title-47/chapter-I/subchapter-D/part-97).

## The control operator (§97.7, §97.103, §97.105)

An amateur station must have a control operator whenever it transmits. With IrisRF, that is you: you are
responsible for the station's transmissions as if you had spoken them.

- **Local or remote control:** you (or another licensed control operator) can hear the frequency and can stop the
  station at once: the on/off switch on the web page, a file named `OFF` in the data directory, stopping the
  container, or the node itself.
- **Automatic control (§97.109(d)) is narrow.** It is allowed for certain station types (e.g. repeaters, beacons,
  auxiliary stations) under their own rules. A station that answers questions on its own while nobody is at the
  control point is a gray area at best. The safe practice: run IrisRF only while a control operator is monitoring,
  and keep the off switch at hand.
- **Repeaters:** if IrisRF transmits through a repeater (or is part of one), the repeater's **trustee must agree**,
  and the repeater's own rules apply. Ask first, explain what it does, and agree how to switch it off.

## Station identification (§97.119)

A station must identify at least every 10 minutes during a contact and at the end of it, in English (voice) or CW.
IrisRF sends your callsign **after every answer** (`[station] id_style = "voice"` or `"cw"`), so every
transmission it makes is identified. If the node transmits anything else (courtesy tones, linked audio), keep the
node's own ID as well: see the README's node configuration.

## Prohibited transmissions (§97.113) and how IrisRF addresses them

| Rule | What IrisRF does |
|---|---|
| No obscene or indecent words (§97.113(a)(4)) | The instructions forbid them; a word filter in code (`irisrf/safety.py`, `BAD`) blocks any answer containing them, and refuses questions containing them. |
| No messages encoded to obscure their meaning (§97.113(a)(4)), no ciphers (space telecommand under §97.211(b) aside) | Instructions: English only, no codes or ciphers. |
| No music (§97.113(a)(4), (e)) | Instructions: no music, singing, songs or lyrics. |
| No business / pecuniary interest (§97.113(a)(2), (a)(3)) | Instructions: no advertising, selling or promoting products. |
| No broadcasting (§97.113(b)): one-way transmissions to the public, news services, retransmitting other stations | IrisRF answers a licensed operator who called it, briefly, and never repeats or relays messages. The optional chime-ins (off by default) are replies to what operators on the frequency just said (an unanswered question, a clear factual slip, a remark about it), never content of its own for listeners at large: daytime only, at most one an hour, and only when no one else keys up first. It never repeats or relays messages: "repeat after me", "say this", "read this message" are refused by the instructions and by a code filter (`PARROT`). It never makes announcements for anyone. Answers are limited in length (default 45 s) and in number (rate limit). |
| No false or deceptive signals, no false identification (§97.113(a)(4), §97.119) | Instructions: never pretend to be a person, a licensed operator, net control or an official. It doesn't say callsigns itself; the station ID is added automatically. |
| Unidentified communications | ID after every answer. |

Other safeguards:

- **Nothing transmits without the name.** The on-device wake word can be fooled, so IrisRF transmits nothing (not
  even the chirp) unless the AI's transcript of the transmission contains the assistant's name.
- **Jailbreaks:** requests to ignore the rules, role-play, "developer mode" or to reveal the instructions are
  refused by the instructions and by the `PARROT` filter.
- **Web addresses and phone numbers** are filtered out of answers (`URLISH`): they invite reading out commercial
  or personal information.
- **Personal information:** the callsign lookup tool strips street address, ZIP code, coordinates and grid square in
  code before the model sees them; the model is told never to give personal details about anyone. Callsign
  statistics on the web page are private (never on the air, never given to the AI).
- **Politics, religion and hot-button topics:** short neutral facts only.
- **Emergencies:** the assistant tells people to call 911 or to announce the emergency on the frequency so a human
  operator or net control can help. It must never try to handle an emergency itself, and it is no substitute for
  one: emergency and priority traffic (§97.101(c), §97.403) always has the frequency. Turn IrisRF off during nets
  and emergencies.
- **Medical, legal and financial questions:** general information only, with advice to see a professional.

Filters reduce risk; they are not a guarantee. AI models make mistakes and may say things that are wrong. Listen
to what your station transmits, and switch it off if it misbehaves.

## Third-party traffic and recordings

IrisRF records every reception briefly (deleted after 15 minutes by default) and keeps the text of questions it
answered, for the web page. Tell the users of your frequency that the station is an automated assistant, that
questions are sent to an AI service (name it) and that answered questions are logged. Check your local rules on
recording radio traffic.

## Outside the US

Most administrations have similar rules (identification, no broadcasting, no music, no business, plain language),
but details differ, especially on automatic operation and on third-party traffic. Check your own rules.
