"""Single sign-on through Cloudflare Access: who is asking, from the signed token Access adds to every request.

Cloudflare Access sits in front of the page (behind a Cloudflare Tunnel) and adds ``Cf-Access-Jwt-Assertion``, a
JWT signed (RS256) by your team's keys, to every request it lets through. IrisRF checks the signature against the
team's public keys (``https://<team>.cloudflareaccess.com/cdn-cgi/access/certs``, cached for an hour), the audience
(the Access application's AUD tag), the issuer and the expiry, then looks the email up in ``[web] access_users``.
The signature check uses the ``cryptography`` package (``pip install irisrf[access]``), never home-made crypto.

Roles: ``admin`` (everything) and ``operator`` (sees the page, may only switch the assistant on and off).
"""

from __future__ import annotations

import base64
import json
import threading
import time
import urllib.request

LEEWAY_S = 60
KEYS_S = 3600
ROLES = ("admin", "operator")


def _b64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class AccessVerifier:
    def __init__(self, team_domain: str, aud: str, users: dict[str, str], fetch=None):
        team = team_domain.strip().removeprefix("https://").strip("/")
        self.issuer, self.aud = f"https://{team}", aud.strip()
        self.certs_url = f"{self.issuer}/cdn-cgi/access/certs"
        self.users = {e.strip().lower(): r for e, r in users.items()}
        for e, r in self.users.items():
            if r not in ROLES:
                raise ValueError(f"access_users: {e} has role {r!r}; use one of {ROLES}")
        self._fetch = fetch or self._get
        self._keys: dict[str, object] = {}
        self._keys_t = 0.0
        self._lock = threading.Lock()

    def _get(self, url: str) -> dict:
        req = urllib.request.Request(url, headers={"User-Agent": "irisrf"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read())

    def _key(self, kid: str):
        from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicNumbers
        with self._lock:
            age = time.time() - self._keys_t
            if kid in self._keys and age < KEYS_S:
                return self._keys[kid]
            if age < 30:
                return self._keys.get(kid)   # fetched moments ago: an unknown kid is no reason to fetch again
            keys = {}
            for k in self._fetch(self.certs_url).get("keys", []):
                if k.get("kty") == "RSA" and k.get("kid"):
                    n, e = int.from_bytes(_b64(k["n"]), "big"), int.from_bytes(_b64(k["e"]), "big")
                    keys[k["kid"]] = RSAPublicNumbers(e, n).public_key()
            self._keys, self._keys_t = keys, time.time()
            return self._keys.get(kid)

    def verify(self, token: str, now: float | None = None) -> str | None:
        """The email in a valid token, or None."""
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        try:
            h64, p64, s64 = token.split(".")
            header, claims = json.loads(_b64(h64)), json.loads(_b64(p64))
        except Exception:
            return None
        if header.get("alg") != "RS256":
            return None                  # never "none" or HS256 with a public key
        try:
            key = self._key(str(header.get("kid", "")))
        except Exception:
            return None                  # can't get the keys: nobody gets in this way
        if key is None:
            return None
        try:
            key.verify(_b64(s64), f"{h64}.{p64}".encode(), padding.PKCS1v15(), hashes.SHA256())
        except (InvalidSignature, ValueError):
            return None
        now = time.time() if now is None else now
        aud = claims.get("aud")
        auds = aud if isinstance(aud, list) else [aud]
        if self.aud not in auds or claims.get("iss") != self.issuer:
            return None
        if float(claims.get("exp", 0)) < now - LEEWAY_S or float(claims.get("nbf", 0)) > now + LEEWAY_S:
            return None
        email = str(claims.get("email", "")).strip().lower()
        return email or None

    def role(self, email: str) -> str | None:
        return self.users.get(email.lower())
