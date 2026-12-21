# Changelog

All notable changes to IrisRF are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/)
and the project uses [semantic versioning](https://semver.org/).

## [Unreleased]

## [0.1.50] - 2026-12-20

### Added
- Jammer watch: talkers cut off. A transmission whose speech is followed by dead carrier to the end, or that ends
  mid-word with no courtesy tone right before a flagged key-up, is logged as "cut off" (with its audio).
- Jammer watch: repeats. A flagged key-up that sounds like an earlier one (the same beep train again) is marked as a
  repeat of the first.
- "Someone just got cut off" button (Repeater tab): keeps the last 3 minutes of recordings as a marked example.
- Cut-offs on the Jammer activity card and the Jamming chart, with their own tile.

### Fixed
- Jammer watch no longer flags the repeater's own tail (a short recording right after a transmission holding only
  the courtesy tone) or this node's own transmissions (its ID, answers, announcements and their jingle).

## [0.1.49] - 2026-12-20

### Fixed
- `kraken` plugin: failed to load (it read the settings before they existed).

## [0.1.48] - 2026-12-20

### Added
- `kraken` plugin: direction finding with KrakenSDR receivers (krakensdr_doa's `DOA_value.html` output). While on,
  it polls each receiver about once a second; every key-up jammer watch flags gets each receiver's bearing over
  that key-up, and two or more receivers give a crossing point. Bearings go into the jammer log and its CSV; a
  `jammer_bearings` tool answers "which way is the jammer?" from real measurements only.
- Plugins page: every installed plugin, whether it's running, and its settings (the Kraken receivers and switch).
- Wide screens: the tabs are a sidebar.

### Fixed
- Talking clock: choosing Classic on the web page saved Friendly.

## [0.1.47] - 2026-12-20

### Added
- Stats tab: sub-tabs (Answers, Topics, Usage, Jamming).
- Jamming: a line chart of dead-carrier key-ups and cut-ins per day (7 days to all time), flagged key-ups by hour
  of day, and the whole log as a CSV download (`/api/jam.csv`). The jammer log is kept for good; the newest 500
  clips are kept.

## [0.1.46] - 2026-12-20

### Changed
- Web page: every On/Off setting is a switch instead of a drop-down.
- Update announcements only play for releases with something to say on the air.

## [0.1.45] - 2026-12-20

### Added
- Jammer warning (`jam_warning`): when jammer watch flags the start of an episode, a plain notice on the air (at most
  every 2 hours) that interference is logged with time and audio and direction finding is being set up.

## [0.1.44] - 2026-12-20

### Added
- Extras, each switched on or off on the web page (Settings, Extras): National Weather Service warnings read on the
  air as soon as they're issued; band conditions (N0NBH / hamqsl.com); satellite passes and an ISS heads-up before
  high passes (CelesTrak elements, SGP4: the new `sats` extra); Parks on the Air spots; net check-ins for net control;
  a morning briefing (band conditions and the day's best ISS pass in the morning introduction).
- Jammer watch: dead-carrier key-ups and cut-ins (the courtesy tone in the middle of someone's transmission) logged
  with their audio, on the Repeater tab's new Jammer activity card.
- Update announcement: after an update, the new version and what's new, once (`announce_updates`).
- Holiday mode: jingle bells (synthesized; the tune is public domain) and a "Ho ho ho!" before announcements, off by
  itself after Christmas Day. Weather alerts stay plain.

## [0.1.43] - 2026-12-20

### Changed
- Net recap: finds the net itself (net control's opening, roll call, close) and recaps only that; check-ins come
  from the roll call; with no net it says so. "The net" looks back 12 hours.

## [0.1.42] - 2026-12-20

### Added
- Net recap (`[recap]`, off by default): "Hey Iris, recap the net" finds the latest net in the last hours (12 by default:
  net control's opening, roll call and close) and sums up only that: how many checked in, the topics and the opinions
  given; with no net, it says so and sums up the ordinary talk. The transcripts are kept for `keep_hours` (24) in
  `recap.jsonl`; `callers` limits who may ask, and opinions are told without callsigns unless `attribute` is on.

## [0.1.41] - 2026-12-19

### Fixed
- Callsign log: each record says whether the station clearly IDed itself (`ided`); "last heard" counts only those, so
  a question like "when was W1ABC last on?" no longer counts as W1ABC being on the air.

## [0.1.40] - 2026-12-19

### Fixed
- Memory: a callsign that's only mentioned ("when was W1ABC last on?", "have you heard W1ABC?") is no longer taken as
  the speaker, so the asker isn't greeted by that station's name or given its notes. The speaker is the caller who
  IDs ("this is W1ABC", "W1ABC, hey…", or the call closing the transmission); when unsure, nobody.

### Added
- `repeater_stats` takes a `callsign` (with `[stats] say_callsigns`): when that station was last heard IDing on the
  repeater.

## [0.1.39] - 2026-12-19

### Added
- `[memory]`: people can ask it to remember things about themselves ("Hey Iris, remember I'm on Sebago Lake"),
  ask what it knows ("what do you know about me?") and say "forget me". Notes are kept only under the callsign
  spoken with the request (or the caller already known in the conversation), never filed under someone named in
  passing.
- `[memory] learn`: a short personality sketch of each operator who IDs clearly on the air (temperament, humor,
  lasting interests), kept by a text model (default `grok-4.7`). No quotes, plans, schedules, health, family, money,
  politics or religion; transcripts are dropped once the sketch is updated. "Forget me" deletes it and stops it.
- `[memory] names`: first names by callsign, so it can greet people by name.
- In a conversation, the caller's name, notes and sketch go into its instructions, theirs only.
- People tab on the web page (admins): every callsign's name, notes and sketch, each deletable.

### Changed
- A livelier personality: quick, warm, a bit cheeky, with a comeback when someone takes a jab at it directly.
  Ribbing only for people who asked for it; never about anyone who isn't talking with it.
- Called by its former name, it just answers; it mentions the new name only if asked.
- Callsigns spoken back to back ("W1ROM, KC1NZD") are now both found; only the second was before.

## [0.1.38] - 2026-12-19

### Added
- `[announce] times`: self-introductions at set local times of day (once each, up to 90 minutes late if the
  frequency is busy) in place of the every-N-minutes spacing.
- `[announce] text`: the whole introduction in your own words, with `{phrase}` and `{name}` filled in.

## [0.1.37] - 2026-12-19

### Changed
- A goodbye to Iris ends the conversation wherever it falls in the transmission, not only at the very end:
  "Thanks, Iris. Goodbye. WX1D, I'll be here on the side" now closes it. "How do you say goodbye?" still doesn't.

## [0.1.36] - 2026-12-18

### Changed
- In a conversation, Iris stays quiet when people talk about her rather than to her: her name after "said",
  "called", "is" and the like, "call her" or "ask her", "the AI". She still answers when her name is spoken to her
  ("thanks Iris", "what do you think, Iris?") and any reply or question without those signs.
- A follow-up over 45 seconds (`follow_long_s`) without her name spoken to her is treated as people talking on the
  frequency, not a reply to her.
- The follow-up chirp now waits until the transcript shows the reply is for her, so a held-back reply makes no sound.
- The model's instructions say the same: talk about her is SKIP.

## [0.1.35] - 2026-12-18

### Fixed
- The overnight guard turned away a licensed station whose callsign the speech recognition misheard ("K P 1 E Z W"
  for KB1EZW: B and P sound alike on the air). A callsign that doesn't check out is now taken as the licensed call
  it was most likely misheard from: one character off a licensed call heard on the node lately, or else the only
  licensed call one sound-alike letter away (B/C/D/E/G/P/T/V/Z, M/N, F/S/X, A/J/K, I/Y, Q/U).
- When a station gives a callsign that still doesn't check out, it now asks them to say it again (at most every two
  minutes) instead of staying silent until the ten-minute limit on asking for a callsign runs out.
- Inside the overnight guard's hours it no longer says "Checking on that" before a question it may yet turn away.

## [0.1.34] - 2026-12-17

### Added
- The talking clock ([clock] in the config; a "Talking clock" card on the Announcements tab with its switch, its
  hours, its wording and "Play it on the air now"). Off by default. Near the top of the hour, when nothing has been
  heard for a minute (the repeater's Morse ID doesn't count), it says the time and the weather at the repeater site
  right now from the nearest NWS station, plus any warning, watch or advisory in effect, then the station ID. If no
  quiet moment comes within 10 minutes of the hour, that hour is skipped. Two wordings: friendly ("Good morning!
  It's ten o'clock in the morning. On Blackstrap Hill it's 28 degrees and clear, with a west wind at 8 miles per
  hour.") and classic ("The time is 10 AM. Blackstrap Hill: 28 degrees, clear, west wind 8 miles per hour.").

## [0.1.33] - 2026-12-17

### Added
- Chiming in without being called ([chime] in the config, and a "Chiming in" card on the Live tab). All off by
  default; three switches:
  - open questions nobody answered ("I wonder how much snow Rangeley got" → a short answer);
  - corrections of a checkable fact stated clearly wrong (a date, a figure, a band edge), offered once, politely;
  - when people talk about the assistant: one short, friendly line.

  It uses the background transcript: a cheap text check picks candidates, then the AI decides (and says SKIP when in
  doubt). Daytime only (never inside the overnight guard's windows), it waits 20 s after the transmission and stays
  quiet if anyone else keys up first (checked again just before it transmits), at most one chime-in per hour (the
  slider: 15 min to 8 h), at most one check with the AI every 3 minutes, no conversation mode afterwards. Each one
  is logged ("CHIME-IN") and listed as "chimed in".
- Operators (not only admins) can change the chime-in switches, for testing them; who changed what is logged.

## [0.1.32] - 2026-12-17

### Fixed
- The transcript rescue (the wake model heard nothing, the background transcript has the name) answered "Oh, okay.
  I was thinking, uh, locally...": "okay, I was" sounds like "okay, Iris", and the answer opened conversation mode,
  so the next remark got an answer too. The rescue now needs the name as spelled; sound-alikes only count when the
  wake model itself fired.

## [0.1.31] - 2026-12-17

### Added
- [guard] announce_every_min: self-introductions inside the guard's windows this far apart (0: the usual spacing).
  With 24-hour on-air hours it introduced itself every 30 minutes all night to an empty repeater.
- Inside the guard's windows (callsign on), the self-introduction tells listeners the rule: "Overnight, from ten at
  night until seven in the morning, I answer licensed stations only, so please give your callsign with your question."

## [0.1.30] - 2026-12-16

### Added
- The overnight guard ([guard] in the config): stricter rules inside its own time windows, for the hours when
  unlicensed jokers try to play with the assistant. Off unless windows are set. Inside a window:
  - it answers only when the question carries a callsign found in the FCC license data (a follow-up in a conversation
    opened with one counts). Otherwise it says once, "Overnight I answer licensed stations only. Please key up again
    with your callsign and your question.", and then stays quiet (asked at most every 10 minutes). If the license data
    can't be reached, the callsign is given the benefit of the doubt.
  - a lower rate limit (6 answers per rate window by default).
  - a tripwire: 3 filter hits (profanity, repeat-after-me, rule-breaking requests) within 15 minutes switch it off
    until the window ends. The web page says so, and its switch turns it back on sooner.
- On the web page: "(overnight guard on)" while inside a guard window.

## [0.1.29] - 2026-12-15

### Fixed
- A slow web search was cut off after 20 s, asked again from scratch, cut off again, and the caller heard nothing
  after "Checking on that". While it searches the web or runs a tool, an answer now gets up to 45 s; an answer that
  started but didn't finish isn't asked again (only a question with no reply at all, or a failed connection, is);
  "Checking on that" is said once per question.
- If an answer still can't be had after "Checking on that", it says so ("Sorry, I couldn't get an answer for that
  one. Please try asking again.") instead of going quiet.

## [0.1.28] - 2026-12-15

### Added
- Self-introductions can end with the forecast at the repeater site, from the National Weather Service ("Weather on
  Blackstrap Hill tonight: areas of fog then light rain, low near 46, light west wind."). Set `[station] site` and
  `coords`, then turn it on with `[announce] weather` or on the Announcements tab. US only; fetched at most every
  30 minutes; if the forecast can't be had, the introduction goes without it.

## [0.1.27] - 2026-12-14

### Added
- Follow-ups get the chirp and the "computing" bleeps too, once the reply is known to be for the assistant (it
  starts with words, not SKIP, or a search or tool starts): about 1 to 1.5 s in, a couple of seconds before the
  answer. A follow-up it skips stays silent.

### Fixed
- Short spoken follow-ups ("why's that?") were dropped: anything under 2 s was taken for the repeater's courtesy
  beep. The beep is now told by its tone (one steady frequency), and follow-ups down to 0.6 s are answered.

## [0.1.26] - 2026-12-14

### Fixed
- When the AI service sends nothing back at all for a transmission of 1.5 s or more, or the connection fails, the
  question is asked once more on a new connection instead of being dropped as noise.
- A made-once clip ("Checking on that", the chirps, the IDs) left empty by a power cut is made again instead of
  failing every time; new spoken clips are synced to the card before use.

## [0.1.25] - 2026-12-14

### Fixed
- A transmission whose recording app_rpt named a hundredth of a second off its logged key (two clock readings) was
  never handled: it waited forever for a file that doesn't exist under that name. The nearest recording within 0.1 s
  is used now, also by the scan while receiving.
- Zero bytes left in handled.txt by a power cut made an old transmission look unhandled after a restart.

## [0.1.24] - 2026-12-14

### Added
- "Computing" bleeps while an answer is being made, instead of silence after the chirp, so people hear it's working
  on it: six soft, rotating variants made from formulas like the chirps. Settings → "While it's working on an
  answer" (or `[ack] thinking = false`) switches back to silence.

## [0.1.23] - 2026-12-14

### Fixed
- Conversation mode answers reactions and questions after an answer ("so business as usual, huh?"): the rule was
  "answer only if clearly said to you", and about one skip in five on 12-14 was a reaction or a question to her.
  Talk that's clearly between other people is still skipped.

## [0.1.22] - 2026-12-14

### Added
- Plugins (docs/PLUGINS.md): extra tools and instructions for the assistant, built in or from separate packages
  (`irisrf.plugins` entry points), each switched on per station with `[plugins.<name>] enabled = true`. One that
  fails to load is logged and skipped.
- The `allstar` plugin: "what are we connected to?" from the node itself (`rpt lstats` / `rpt nodes`, read only:
  any other command is refused in code).

## [0.1.21] - 2026-12-14

### Fixed
- A reply in a conversation is judged by when it starts: a long one begun inside the follow-up window (`follow_s`)
  but ending after it was taken for ordinary talk and not answered.

## [0.1.20] - 2026-12-14

### Fixed
- A wake word in the middle of a long transmission is heard: the end-of-transmission scan covers only the first and
  last `window_s` (a full scan on a Pi takes about as long as the audio), so the middle is now scanned while it's
  being received (`wake.stream`, one CPU core while people talk; nothing for short transmissions).
- A transmission could be taken as finished during a short break between keyups, when the recording's last write
  came before the logged unkey; the keyups after it were then dropped. It now also waits for the key log's unkey
  time, and keyups that continue a transmission already handled are handled as their own.

## [0.1.19] - 2026-12-14

### Fixed
- The name check that confirms a wake word now also accepts the name as speech-to-text spells it with an accent or
  a fast "Hey Iris": the word or two after "hey/hi/ok" that sound like one of the names ("Hey, I was", "Hey Irish",
  "Hey Eris"...), not only the exact spellings in `aliases`. It still needs the wake word and the "hey" first: just
  mentioning the name doesn't count.

## [0.1.18] - 2026-12-14

### Added
- Settings → Station has a Location field (town and state): weather and local questions that don't say where mean
  here. It takes effect at once; `[station] location` in the config is the starting value.

## [0.1.17] - 2026-12-14

### Fixed
- "Hey Iris" <unkey> "are you there?": a transmission that is only the wake word now waits up to 6 seconds
  (`[limits] name_wait_s`) for the question, and answers the two together. Before, the name alone was dropped as too
  short and the question, which had no wake word, was ignored.

## [0.1.16] - 2026-12-14

### Added
- Requests from the air: "Hey Iris, make a note: ..." (a problem, a wish, a wrong answer) is saved with the
  `note_feedback` tool in the person's words, with their callsign if they gave it, and confirmed in one short line
  without promising a fix. A new Requests tab lists them; admins mark them done or delete them. At most 20 a day,
  500 characters each (`[feedback]` in the config).

## [0.1.15] - 2026-12-14

### Fixed
- Questions about a callsign's QRZ lookups or views ("how many lookups on QRZ for KC1ABC?") are answered again (by
  web search): 0.1.12's guard didn't count "lookups" as asking about a callsign, and the instructions' "never web
  search for people" kept the model from looking up public QRZ page stats. A callsign said after the assistant's
  name is now always what's being asked about; one said before it is still the caller's own ID.

## [0.1.14] - 2026-12-14

### Added
- Invite more people: Settings > Users makes a one-time link (24 hours) for an operator (on/off switch only) or an
  admin. The person picks their user name and password, scans a QR code into their authenticator app, types one
  code, and can add a passkey. Each person signs in as themselves; removing them signs them out at once.
- An Account tab for everyone: who you're signed in as, your own passkeys, and Sign out.

## [0.1.13] - 2026-12-14

### Added
- Passkeys: add one under Settings (over the page's https address, `[web] public_url`), then sign in with your
  fingerprint, face or device PIN instead of the password and code. Verified with py_webauthn; user verification
  required; single-use, server-side challenges; failed attempts count toward the lockout.

### Changed
- Cloudflare Access single sign-on is now an option (`[web] access_sso`, off by default): through the tunnel the
  page shows its own sign-in page (password and code, or a passkey) unless it's switched on.

### Fixed
- A usage-meter test no longer depends on timing.

## [0.1.12] - 2026-12-14

### Fixed
- A caller giving their own callsign before a question ("AC1UCX, hey Iris, when do the Patriots play?") is no longer
  looked up, and a misheard call is no longer announced as "not in the FCC database". The callsign lookup runs only
  when the transmission asks about a callsign; the instructions and the tool's description say the same.

## [0.1.11] - 2026-12-14

### Changed
- The repeater's Morse ID is recognised (one steady, keyed tone) and logged as "repeater ID": it no longer ends a
  quiet spell, so self-introductions can play between IDs. It is never answered, transcribed or taken as a follow-up.

## [0.1.10] - 2026-12-14

### Fixed
- The page ignores query strings when routing: Cloudflare Access lands on `/?__cf_access_message=...` after
  signing in or out, which showed "not found".

## [0.1.9] - 2026-12-14

### Added
- Single sign-on through Cloudflare Access: through the tunnel, IrisRF verifies Access's signed token and signs the
  person in by email, so there is one sign-in instead of two. The sign-in page stays for the LAN.
- Roles: `admin`, and `operator`, who may only switch the assistant on and off. The page hides what an operator
  can't use. Switching on or off, settings changes and "play now" are logged with who did them.

## [0.1.8] - 2026-12-14

### Changed
- The sign-in page says nothing about what the page controls.

## [0.1.7] - 2026-12-14

### Fixed
- Signing in from a browser was refused as a "cross-site request" (the page asked for no referrer, so browsers sent
  `Origin: null`): same-site checks now use `Sec-Fetch-Site`, and the referrer policy is `same-origin`.

## [0.1.6] - 2026-12-14

### Changed
- The sign-in page says "Sign in to IrisRF" and shows nothing about the station.
- HTTP Basic auth is off by default (`[web] basic_auth = true` turns it back on for scripts): a browser that
  remembered the old password box skipped the sign-in page.

## [0.1.5] - 2026-12-14

### Added
- Sign-in page for the web page (replaces the browser's password box): optional authenticator (TOTP) codes
  (`[web] totp_file`, `irisrf totp`), signed session cookies that survive restarts, sign out, lockout after failed
  tries, every sign-in logged. Basic auth stays for scripts on direct connections only. See SECURITY.md for putting
  the page behind a tunnel.

## [0.1.4] - 2026-12-14

### Added
- Heard callsigns are checked against the FCC license data (callook.info, `[tracker] verify`, on by default): a call
  speech-to-text misheard ("KZ1NZD" for "KC1NZD", "WX1DW" for "WX1D") is merged into the licensed call it is one
  character off from, and one that matches nothing is dropped, so stats and the web page don't count stations twice.
  Each call is looked up once (cached: 30 days, 7 for unlicensed); history is checked at start, one lookup a second.

## [0.1.3] - 2026-12-14

### Fixed
- Follow-ups shorter than `[limits] follow_min_s` (2 s) are skipped instead of sent to the AI. The repeater's courtesy
  beep after every answer came back as a 1.5 s "follow-up"; the AI never replies to a beep, so it held the next real
  follow-up up for 8-9 s.

## [0.1.2] - 2026-12-14

### Fixed
- In conversation mode, a follow-up that says her name ("thank you, Iris", "goodbye, Iris") is a follow-up even
  when the wake model fires on the name; it was thrown out as a false wake because it didn't start with "Hey Iris".

## [0.1.1] - 2026-12-14

### Fixed
- A short follow-up with no words in it (a kerchunk) is no longer logged as a backend error: when the realtime
  backend sends nothing back at all, there is nothing to answer.
- The 15-second gap between answers no longer applies to replies in a conversation, and it is skipped quietly:
  "I've answered a lot of questions" is said only when the real limit (answers per 10 minutes) is reached.

## [0.1.0] - 2026-12-14

First public version, refactored from a private single-station prototype.

### Added
- `repeater_stats` tool for every backend: busiest hours and days (only with enough history), airtime, stations
  heard, topics of the questions asked of the assistant; most-heard callsigns only with `[stats] say_callsigns`.
- Self-introductions (`[announce]`): how often, quiet time, days and time windows (may run past midnight),
  greeting and role text, chime first; an Announcements tab on the web page with "play now" (waits for a quiet
  moment).
- Several wake word models side by side (`[wake] models`, `thresholds`, `phrases`), scores scaled to one
  sensitivity setting; rename mode (`[assistant] former_name`): the old name still works and callers get a reminder.
- Private captures, off by default (`[capture]`): demo exchanges, and wake word calls from the air labelled
  wake / missed / false_wake / near_miss / unverified for training; switches on the web page.
- Extra function tools for backends (`irisrf/functions.py`), next to the callsign lookup.
- docs/PRIVACY.md; README sections on proper use and licensing; repository URLs.
- On-air hours (`[on_air]`, default 07:00 to 22:00 every day): one schedule for answering (wake word, follow-ups,
  transcript rescues) and self-introductions; "Play now" ignores it. Editable on the Settings tab; the status
  line says when it's outside the hours or the off switch is on.
- Station settings on the web page (Settings, Station): station callsign (new spoken and Morse IDs, "stroke" for a
  /suffix), licensee / control operator (`station.licensee`) and optional name (`station.operator_name`), added
  to each session's instructions; kept in `settings.json`.
- Usage meter (Stats tab): per call audio in and out, tool calls and token counts when the backend reports them;
  today / 7 days / this month with speech-to-text minutes. Optional provider account usage (`[usage]`) with
  admin keys entered on the web page and kept in a 0600 file: xAI (percent of the spending limit), OpenAI and
  Anthropic (this month's cost). Failures show on the page.
- Wake word training tools: hard-negative mining, RNN and deeper heads, positives at a transmission start and in
  heavy hiss, hand-picked near misses.

### Changed
- `[announce] windows` and `days` moved to `[on_air]`: self-introductions follow the on-air hours.
- The web page takes the assistant's name and wake phrase from the config everywhere.
- Goodbye and sleep words must name the assistant ("Goodbye, Iris", "Iris, go to sleep"): a "thanks" to another
  ham no longer ends conversation mode.

### Added (core)
- Archive watcher for app_rpt `archivedir` with joining of receptions less than 0.8 s apart.
- On-device wake word (openWakeWord, 80 ms steps, first and last 12 s of long transmissions).
- Backends: `xai_realtime`, `openai_realtime`, `pipeline` (xAI / OpenAI / faster-whisper STT, OpenAI-compatible
  or Anthropic LLM, xAI / OpenAI / Piper TTS); `gemini_live` outline.
- Name confirmation from the transcript before anything is transmitted; transcript rescue for missed wake words,
  answered at most once.
- Chirp after confirmation, silent hold clips, "Checking on that.", rate limit with spoken notice, safety filters,
  answer length limit cut at a pause, soft limiter, voice or CW ID after every answer.
- Conversation mode, 5-minute context memory, sleep and goodbye words.
- Callsign lookup tool (callook.info), trimmed to on-air-safe fields in code.
- Web page with status, Q&A playback, charts, callsign statistics, sounds and live settings; `irisrf demo`.
- Docker image (linux/amd64, linux/arm64), CI and release workflows.

### Fixed (compared with the prototype)
- Every transmission is now passed to the background transcript; the prototype returned before that step when the
  wake model found nothing, so the transcript rescue and the callsign statistics never saw those transmissions.
- Recording keys with hundredths of a second are merged by their real time gap.
