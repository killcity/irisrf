# Contributing to IrisRF

Thanks for helping! Bug reports, on-air experience, backend integrations and docs are all welcome.

## Development setup

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,wake,realtime]"
pip install --no-deps openwakeword==0.6.0
ruff check .
pytest -q
irisrf demo        # the web page with made-up data
```

## Ground rules

- **No real keys or personal data in tests, examples or docs.** Tests use the mock HTTP and websocket servers in
  `tests/conftest.py`. Use `N0CALL`-style placeholder callsigns (a one-letter prefix with a four-letter suffix,
  which the FCC doesn't issue), example names ("Pat Example"), "Anytown, ST", and documentation IP addresses
  (192.0.2.x).
- **Keep the on-air safeguards.** Changes must not let anything be transmitted before the assistant's name is
  confirmed in the transcript, and must keep the station ID after every answer, the filters, the rate limit and
  the answer-length limit. Explain any change to `irisrf/prompt.py` or `irisrf/safety.py` in the pull request.
- **Keep the documented fixed points** (they are commented in the code): 80 ms wake steps, the scan past the first
  crossing, first and last windows, the 0.8 s merge gap, the answer-once guard, the hold clips.
- **Licenses.** Only add dependencies with licenses compatible with Apache-2.0 for anything we ship, and update
  `THIRD-PARTY-NOTICES.md` and `docs/LICENSE-AUDIT.md`. Don't add model files to the repository. Don't import
  GPL code into the package (call GPL programs as separate processes, as we do with Piper).
- Code style: `ruff check .` must pass; type hints where they help; comments say *why*.
- By contributing you agree that your contribution is licensed under the Apache License 2.0.

## Pull requests

Small, focused pull requests with a test are easiest to review. Describe how you tested it, and on which radio
setup if it changes on-air behavior.
