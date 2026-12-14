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
- Sign-in page with a password, and an authenticator (TOTP) code when `[web] totp_file` is set (make the secret
  with `irisrf totp secrets/web_totp`). A signed, HttpOnly, SameSite=Strict session cookie (Secure over HTTPS) lasts
  7 days; changing the password or the TOTP secret signs everyone out. Each code works once.
- 5 failed sign-ins from one address in 15 minutes lock that address for 15 minutes; 20 from all addresses together
  lock sign-in for everyone for 15 minutes. Every sign-in, good or bad, is written to the log.
- HTTP Basic auth (for scripts) is off by default (`[web] basic_auth`); when on, it works only on direct connections
  and only without TOTP: a request that came through a proxy or tunnel must use the sign-in page. Cross-site POSTs are refused; pages can't be framed.
- On its own the page is plain HTTP for your **LAN**. Never forward port 8090. For remote access use a VPN
  (WireGuard, Tailscale) or a tunnel with TLS (Cloudflare Tunnel) **and** an access layer in front of it
  (Cloudflare Access, with only your operators' accounts allowed), plus TOTP. The page can transmit (self-introduction)
  and switch the assistant off: give access only to people you trust as control operators.
- **Passkeys** (`[web] public_url`, the page's https address): signed in, add one under Settings; afterwards the
  sign-in page offers "Sign in with a passkey", which stands in for the password and the code. User verification
  (fingerprint, face or PIN) is required, the challenge is random, server-side, single-use and expires in five
  minutes, and the browser only releases the passkey on the exact site it was made for, so it can't be phished.
  Verified with the py_webauthn library. Failed passkey sign-ins count toward the same lockout. Browsers allow
  passkeys only over HTTPS: on a plain-HTTP LAN address use the password and code.
- **Invited users**: an admin makes a one-time invitation link (Settings > Users, valid 24 hours, kept only as a
  SHA-256 hash). The person picks a user name and a password (12+ characters, stored as an scrypt hash), scans a
  QR code into an authenticator app and proves it with one code, and may add a passkey. Each person signs in as
  themselves; roles are `admin` and `operator` (the on/off switch only). Removing a user signs them out at once and
  deletes their passkeys. Kept in `data/users.json` (0600). Every sign-in, invitation, removal and change is logged
  with who did it. Opening or accepting a bad invitation link counts toward the lockout.
- **Single sign-on through Cloudflare Access** (optional, off by default: `[web] access_sso = true` plus
  `access_team_domain`, `access_aud`, `access_users`): every request
  that came through the tunnel must carry Access's signed token (`Cf-Access-Jwt-Assertion`). IrisRF checks its RS256
  signature against your team's published keys, the application's AUD tag, the issuer and the expiry, then looks the
  email up in `access_users`. No valid token, or an email not on the list: nothing, not even the sign-in page (the
  password is not a way in through the tunnel). Roles: `admin` (everything) and `operator` (sees the page, may only
  switch the assistant on and off). Changes are logged with who made them. On the LAN the sign-in page still works.
  Keep the Access policy and `access_users` in step: both must allow a person.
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
