"""Passkeys (WebAuthn) for the web sign-in, using the py_webauthn library (``pip install irisrf[passkey]``).

A passkey lives on the person's phone, computer or security key and is unlocked with their fingerprint, face or PIN:
signing in with one stands in for the password *and* the authenticator code, and it can't be phished (it only
works on the site it was made for). Browsers allow passkeys only over HTTPS, so they need ``[web] public_url``
(e.g. the Cloudflare Tunnel's ``https://iris.example.org``); on a plain-HTTP LAN address the password page is the
way in.

Stored in ``data/passkeys.json`` (0600): each passkey's id, public key, signature counter, a name, and when it was
added and last used. Public keys aren't secrets, but nobody else needs to read them. Challenges are random, kept
server-side, used once and expire after five minutes.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import threading
import time
from urllib.parse import urlsplit

CHALLENGE_S = 300
MAX_PASSKEYS = 20


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def available() -> bool:
    try:
        import webauthn  # noqa: F401
        return True
    except ImportError:
        return False


class Passkeys:
    def __init__(self, path: str, public_url: str, user: str, name: str = "IrisRF"):
        u = urlsplit(public_url.strip())
        if u.scheme != "https" or not u.hostname:
            raise ValueError("[web] public_url must be an https:// address for passkeys")
        self.path, self.user, self.name = path, user, name
        self.rp_id = u.hostname
        self.origin = f"https://{u.netloc}"
        self._lock = threading.Lock()
        self._challenges: dict[str, tuple[str, bytes, float]] = {}   # token -> (kind, challenge, expires)

    # ---- storage
    def _load(self) -> list[dict]:
        try:
            with open(self.path) as f:
                return json.load(f)
        except (OSError, ValueError):
            return []

    def _save(self, keys: list[dict]) -> None:
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(keys, f, indent=1)
        os.replace(tmp, self.path)

    def count(self) -> int:
        return len(self._load())

    def _owner(self, p: dict) -> str:
        return p.get("user") or self.user          # passkeys from before there were more users: the admin's

    def listing(self, user: str | None = None) -> list[dict]:
        return [{k: p.get(k) for k in ("id", "name", "added", "last_used")} | {"user": self._owner(p)}
                for p in self._load() if user is None or self._owner(p) == user]

    def remove(self, cred_id: str, user: str | None = None) -> bool:
        """Remove one passkey (only that user's when ``user`` is given)."""
        with self._lock:
            keys = self._load()
            left = [p for p in keys if not (p["id"] == cred_id and (user is None or self._owner(p) == user))]
            if len(left) == len(keys):
                return False
            self._save(left)
            return True

    def remove_user(self, user: str) -> int:
        with self._lock:
            keys = self._load()
            left = [p for p in keys if self._owner(p) != user]
            if len(left) != len(keys):
                self._save(left)
            return len(keys) - len(left)

    # ---- challenges
    def _challenge(self, kind: str) -> tuple[str, bytes]:
        now = time.time()
        with self._lock:
            for t in [t for t, (_, _, exp) in self._challenges.items() if exp < now]:
                del self._challenges[t]
            if len(self._challenges) > 100:
                self._challenges.pop(next(iter(self._challenges)))
            token, ch = secrets.token_urlsafe(24), secrets.token_bytes(32)
            self._challenges[token] = (kind, ch, now + CHALLENGE_S)
            return token, ch

    def _take(self, token: str, kind: str) -> bytes | None:
        with self._lock:
            got = self._challenges.pop(str(token), None)
        if not got or got[0] != kind or got[2] < time.time():
            return None
        return got[1]

    # ---- adding a passkey (signed in already)
    def register_options(self, user: str | None = None) -> dict:
        from webauthn import generate_registration_options, options_to_json
        from webauthn.helpers.structs import (
            AuthenticatorSelectionCriteria,
            PublicKeyCredentialDescriptor,
            ResidentKeyRequirement,
            UserVerificationRequirement,
        )
        user = user or self.user
        token, ch = self._challenge("register:" + user)
        opts = generate_registration_options(
            rp_id=self.rp_id, rp_name=self.name, user_name=user, user_id=user.encode(), challenge=ch,
            exclude_credentials=[PublicKeyCredentialDescriptor(id=unb64u(p["id"])) for p in self._load()
                                 if self._owner(p) == user],
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.REQUIRED))
        return {"token": token, "options": json.loads(options_to_json(opts))}

    def register(self, token: str, credential: dict, name: str, user: str | None = None) -> dict:
        from webauthn import verify_registration_response
        user = user or self.user
        ch = self._take(token, "register:" + user)        # a challenge made for one user can't add to another
        if ch is None:
            raise ValueError("that took too long: try again")
        v = verify_registration_response(credential=credential, expected_challenge=ch, expected_rp_id=self.rp_id,
                                         expected_origin=self.origin, require_user_verification=True)
        entry = {"id": b64u(v.credential_id), "key": b64u(v.credential_public_key), "count": v.sign_count,
                 "name": (str(name).strip() or "Passkey")[:40], "added": time.strftime("%Y-%m-%d %H:%M"),
                 "last_used": None, "user": user}
        with self._lock:
            keys = self._load()
            if len(keys) >= MAX_PASSKEYS:
                raise ValueError(f"at most {MAX_PASSKEYS} passkeys: remove one first")
            keys.append(entry)
            self._save(keys)
        return {k: entry[k] for k in ("id", "name", "added", "last_used")}

    # ---- signing in
    def login_options(self) -> dict:
        from webauthn import generate_authentication_options, options_to_json
        from webauthn.helpers.structs import PublicKeyCredentialDescriptor, UserVerificationRequirement
        token, ch = self._challenge("login")
        opts = generate_authentication_options(
            rp_id=self.rp_id, challenge=ch, user_verification=UserVerificationRequirement.REQUIRED,
            allow_credentials=[PublicKeyCredentialDescriptor(id=unb64u(p["id"])) for p in self._load()])
        return {"token": token, "options": json.loads(options_to_json(opts))}

    def login(self, token: str, credential: dict) -> tuple[str, str] | None:
        """(user, passkey name) when the sign-in is good, else None (never raises for a bad attempt)."""
        from webauthn import verify_authentication_response
        ch = self._take(token, "login")
        if ch is None or not isinstance(credential, dict):
            return None
        with self._lock:
            keys = self._load()
            p = next((p for p in keys if p["id"] == credential.get("id")), None)
            if p is None:
                return None
            try:
                v = verify_authentication_response(
                    credential=credential, expected_challenge=ch, expected_rp_id=self.rp_id,
                    expected_origin=self.origin, credential_public_key=unb64u(p["key"]),
                    credential_current_sign_count=int(p.get("count", 0)), require_user_verification=True)
            except Exception:
                return None
            p["count"], p["last_used"] = v.new_sign_count, time.strftime("%Y-%m-%d %H:%M")
            self._save(keys)
            return self._owner(p), p["name"]
