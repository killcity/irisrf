"""Sign-in for the web page: password + optional TOTP code, signed session cookies, lockout. Standard library only.

* TOTP: RFC 6238 (HMAC-SHA1, 30 s, 6 digits, one step of clock drift either way); a code is accepted once.
* Sessions: ``user|expiry|nonce`` signed with HMAC-SHA256. The key is a random file in the data folder mixed with the
  password and TOTP secret, so changing either signs everyone out. Survives restarts, nothing kept per session.
* Lockout: 5 failed sign-ins from one address in 15 minutes lock that address for 15 minutes; 20 failures from all
  addresses together lock sign-in for everyone for 15 minutes (a slow, spread-out guess). A failure waits 1 s.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import struct
import threading
import time

SESSION_S = 7 * 86400
WINDOW_S, PER_IP, GLOBAL, LOCK_S = 900.0, 5, 20, 900.0


# ------------------------------------------------------------------------------------------------------------ TOTP
def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _b32(s: str) -> bytes:
    s = s.strip().replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def totp(secret: str, counter: int) -> str:
    h = hmac.new(_b32(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    return f"{(struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def totp_uri(secret: str, account: str, issuer: str = "IrisRF") -> str:
    from urllib.parse import quote
    return (f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret}&issuer={quote(issuer)}"
            "&algorithm=SHA1&digits=6&period=30")


class TotpChecker:
    def __init__(self):
        self._used: dict[str, int] = {}     # secret fingerprint -> last counter accepted (no replays)
        self._lock = threading.Lock()

    def check(self, secret: str, code: str, now: float | None = None) -> bool:
        code = "".join(c for c in str(code) if c.isdigit())
        if len(code) != 6:
            return False
        now = time.time() if now is None else now
        fp = hashlib.sha256(secret.encode()).hexdigest()[:16]
        c0 = int(now // 30)
        for c in (c0 - 1, c0, c0 + 1):
            if hmac.compare_digest(totp(secret, c), code):
                with self._lock:
                    if c <= self._used.get(fp, -1):
                        return False          # this code (or a newer one) was already used
                    self._used[fp] = c
                return True
        return False


# ------------------------------------------------------------------------------------------------------- sessions
class Sessions:
    def __init__(self, key: bytes):
        self.key = key

    def _sig(self, payload: str, binding: str) -> str:
        k = hmac.new(self.key, binding.encode(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(hmac.new(k, payload.encode(), hashlib.sha256).digest()).decode().rstrip("=")

    def make(self, user: str, binding: str, now: float | None = None) -> str:
        exp = int((time.time() if now is None else now) + SESSION_S)
        payload = f"{user}|{exp}|{secrets.token_urlsafe(9)}"
        return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=") + "." + self._sig(payload, binding)

    @staticmethod
    def peek(token: str) -> str | None:
        """The user name a token claims, NOT verified: only to pick which binding to check it against."""
        try:
            p64 = token.split(".", 1)[0]
            return base64.urlsafe_b64decode(p64 + "=" * (-len(p64) % 4)).decode().split("|", 1)[0]
        except Exception:
            return None

    def check(self, token: str, binding: str, now: float | None = None) -> str | None:
        """The user name, or None (forged, expired, or the password / TOTP secret changed since)."""
        try:
            p64, sig = token.split(".", 1)
            payload = base64.urlsafe_b64decode(p64 + "=" * (-len(p64) % 4)).decode()
            user, exp, _ = payload.split("|", 2)
        except Exception:
            return None
        if not hmac.compare_digest(sig, self._sig(payload, binding)):
            return None
        if int(exp) < (time.time() if now is None else now):
            return None
        return user


def load_key(path: str | None) -> bytes:
    """The signing key: kept in ``path`` (created 0600 when missing), or random for this process only."""
    if not path:
        return secrets.token_bytes(32)
    try:
        with open(path, "rb") as f:
            k = f.read()
        if len(k) >= 32:
            return k
    except OSError:
        pass
    k = secrets.token_bytes(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(k)
    return k


# -------------------------------------------------------------------------------------------------------- lockout
class Limiter:
    def __init__(self):
        self.fails: dict[str, list[float]] = {}
        self.all: list[float] = []
        self.locked: dict[str, float] = {}
        self.locked_all = 0.0
        self._lock = threading.Lock()

    def blocked(self, ip: str, now: float | None = None) -> float:
        """Seconds until this address may try again (0: it may now)."""
        now = time.time() if now is None else now
        with self._lock:
            return max(0.0, self.locked.get(ip, 0.0) - now, self.locked_all - now)

    def fail(self, ip: str, now: float | None = None) -> None:
        now = time.time() if now is None else now
        with self._lock:
            f = [t for t in self.fails.get(ip, []) if now - t < WINDOW_S] + [now]
            self.fails[ip] = f
            self.all = [t for t in self.all if now - t < WINDOW_S] + [now]
            if len(f) >= PER_IP:
                self.locked[ip] = now + LOCK_S
            if len(self.all) >= GLOBAL:
                self.locked_all = now + LOCK_S
            if len(self.fails) > 10000:   # never grows without bound
                self.fails = {k: v for k, v in self.fails.items() if now - v[-1] < WINDOW_S}

    def ok(self, ip: str) -> None:
        with self._lock:
            self.fails.pop(ip, None)
