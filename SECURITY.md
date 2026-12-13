# Security

## Reporting a vulnerability

Please report security problems privately through GitHub's "Report a vulnerability" (Security tab of the
repository) rather than in a public issue. We will reply as soon as we can.

## Running IrisRF safely

**API keys**
- Keep keys out of `config.toml`: use `key_env` (an environment variable) or `key_file` (e.g. a Docker secret
  mounted read-only at `/run/secrets/...`, `chmod 600`). `config.toml`, `secrets/` and `*.key` are in
  `.gitignore`: never commit them.
- Use a dedicated key for IrisRF with a spending limit at the provider. Anyone on the frequency can make the station
  use it (the rate limit caps how much).

**Asterisk manager (AMI) user**
- Give IrisRF its own manager.conf user with a long random secret, allowed from `127.0.0.1` only
  (`deny = 0.0.0.0/0.0.0.0`, `permit = 127.0.0.1/255.255.255.255`) and only `read = command`, `write = command`.
- Bind the manager interface to localhost (`bindaddr = 127.0.0.1`). Never forward port 5038.
- IrisRF only sends `rpt localplay` commands, and rejects command strings with line breaks.

**Web page**
- It is meant for your **LAN only**: password protected (HTTP Basic), but plain HTTP. Never forward port 8090 to the
  internet. For remote access use a VPN (WireGuard, Tailscale) or put it behind a reverse proxy with TLS and its own
  authentication.
- Set a strong password (`password_env` / `password_file`). You can bind it to one interface with `[web] bind`, or
  switch it off (`enabled = false`).
- The page shows questions people asked on the air and callsigns heard: treat it as private.
- `irisrf demo` has **no password** and binds to 127.0.0.1 by default; it serves only made-up data.

**The container**
- The image runs as a non-root user (uid 1000). It needs read access to the node's recordings and write access to
  the play directory and `/data`, nothing else. Host networking is used only to reach the manager interface on
  127.0.0.1.

**Data kept**
- Recordings are deleted after 15 minutes (`keep_recordings_s`). The activity log keeps the text of questions the
  assistant was asked and its answers; the callsign log keeps callsigns and times, not words. Delete `/data` to
  remove everything.
