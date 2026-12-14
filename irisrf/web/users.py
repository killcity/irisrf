"""More people on the web page: invited users, each with their own password, authenticator code and passkeys.

The station's own login (``[web] user`` with ``password_file`` / ``totp_file``) is always the admin. Everyone else
comes in by invitation: an admin makes a one-time link (valid 24 hours) for a role, the person opens it, picks a user
name and a password, scans a QR code into their authenticator app and proves it with one code. Roles: ``admin``
(everything) and ``operator`` (sees the page, may only switch the assistant on and off).

Kept in ``data/users.json`` (0600): user name, role, scrypt password hash and salt, TOTP secret, when created and
last signed in; invitations only as a SHA-256 hash of the link's secret, so the file can't be used to accept one.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

from . import auth

INVITE_S = 24 * 3600
ROLES = ("admin", "operator")
NAME_RE = re.compile(r"[a-z0-9][a-z0-9_.-]{1,23}")
MIN_PASSWORD = 12
MAX_USERS = 20


def _hash(pw: str, salt: bytes) -> bytes:
    return hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)


def _th(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Users:
    def __init__(self, path: str, reserved: tuple[str, ...] = ()):
        self.path = path
        self.reserved = {r.lower() for r in reserved}
        self._lock = threading.Lock()
        self._dummy = (secrets.token_bytes(16), b"")     # for timing: unknown names still cost one scrypt

    # ---- storage
    def _load(self) -> dict:
        try:
            with open(self.path) as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        d.setdefault("users", [])
        d.setdefault("invites", [])
        now = time.time()
        d["invites"] = [i for i in d["invites"] if i.get("expires", 0) > now]
        return d

    def _save(self, d: dict) -> None:
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(d, f, indent=1)
        os.replace(tmp, self.path)

    def _find(self, d: dict, name: str) -> dict | None:
        return next((u for u in d["users"] if u["name"] == str(name).lower()), None)

    # ---- users
    def count(self) -> int:
        return len(self._load()["users"])

    def role(self, name: str) -> str | None:
        u = self._find(self._load(), name)
        return u["role"] if u else None

    def binding(self, name: str) -> str | None:
        """Mixed into the user's session signature: a new password or code secret, or removal, signs them out."""
        u = self._find(self._load(), name)
        return f"{u['name']}\n{u['role']}\n{u['hash']}\n{u['totp']}" if u else None

    def totp_secret(self, name: str) -> str | None:
        u = self._find(self._load(), name)
        return u["totp"] if u else None

    def check_password(self, name: str, pw: str) -> bool:
        u = self._find(self._load(), name)
        salt, want = (bytes.fromhex(u["salt"]), bytes.fromhex(u["hash"])) if u else self._dummy
        got = _hash(pw[:256], salt)
        return bool(u) and hmac.compare_digest(got, want)

    def touch(self, name: str) -> None:
        with self._lock:
            d = self._load()
            u = self._find(d, name)
            if u:
                u["last_signin"] = time.strftime("%Y-%m-%d %H:%M")
                self._save(d)

    def listing(self) -> dict:
        d = self._load()
        return {"users": [{k: u.get(k) for k in ("name", "role", "created", "last_signin", "invited_by")}
                          for u in d["users"]],
                "invites": [{"id": i["id"], "role": i["role"], "by": i.get("by"),
                             "expires": time.strftime("%a %H:%M", time.localtime(i["expires"]))} for i in d["invites"]]}

    def remove(self, name: str) -> bool:
        with self._lock:
            d = self._load()
            u = self._find(d, name)
            if not u:
                return False
            d["users"].remove(u)
            self._save(d)
            return True

    # ---- invitations
    def invite(self, role: str, by: str) -> str:
        """A new one-time invitation; returns its secret token (for the link). Only its hash is kept."""
        if role not in ROLES:
            raise ValueError(f"role must be one of {ROLES}")
        with self._lock:
            d = self._load()
            if len(d["users"]) + len(d["invites"]) >= MAX_USERS:
                raise ValueError(f"at most {MAX_USERS} users and open invitations")
            token = secrets.token_urlsafe(24)
            d["invites"].append({"id": secrets.token_hex(4), "hash": _th(token), "role": role, "by": by,
                                 "expires": time.time() + INVITE_S, "totp": auth.new_totp_secret()})
            self._save(d)
            return token

    def cancel(self, invite_id: str) -> bool:
        with self._lock:
            d = self._load()
            left = [i for i in d["invites"] if i["id"] != invite_id]
            if len(left) == len(d["invites"]):
                return False
            d["invites"] = left
            self._save(d)
            return True

    def pending(self, token: str) -> dict | None:
        """The open invitation for this link's token (role, TOTP secret to show), or None."""
        h = _th(str(token))
        return next((dict(i) for i in self._load()["invites"] if hmac.compare_digest(i["hash"], h)), None)

    def accept(self, token: str, name: str, pw: str, code: str, totp: auth.TotpChecker) -> dict:
        """Create the user from an invitation. Raises ValueError with a message for the person."""
        name = str(name).strip().lower()
        if not NAME_RE.fullmatch(name):
            raise ValueError("Pick a user name of 2 to 24 letters, digits, dots, dashes or underscores.")
        if len(pw) < MIN_PASSWORD or len(pw) > 256:
            raise ValueError(f"Use a password of at least {MIN_PASSWORD} characters.")
        with self._lock:
            d = self._load()
            inv = next((i for i in d["invites"] if hmac.compare_digest(i["hash"], _th(str(token)))), None)
            if inv is None:
                raise LookupError("This invitation has expired or was already used. Ask for a new one.")
            if name in self.reserved or self._find(d, name):
                raise ValueError("That user name is taken. Pick another.")
            if not totp.check(inv["totp"], code):
                raise PermissionError("That code didn't match. Check your authenticator app's clock and try the new code.")
            salt = secrets.token_bytes(16)
            u = {"name": name, "role": inv["role"], "salt": salt.hex(), "hash": _hash(pw, salt).hex(),
                 "totp": inv["totp"], "created": time.strftime("%Y-%m-%d %H:%M"), "last_signin": None,
                 "invited_by": inv.get("by")}
            d["invites"].remove(inv)
            d["users"].append(u)
            self._save(d)
            return {"name": name, "role": u["role"]}


def qr_svg(text: str) -> str:
    """A QR code as an inline SVG data URI (segno; nothing fetched from elsewhere)."""
    import base64
    import io

    import segno
    b = io.BytesIO()
    segno.make(text, error="m").save(b, kind="svg", scale=5, border=3, dark="#000", light="#fff")
    return "data:image/svg+xml;base64," + base64.b64encode(b.getvalue()).decode()
