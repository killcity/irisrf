"""The password-protected web page (stdlib http.server). See SECURITY.md before putting it on the internet.

The page polls /api/state every 2 s; settings are POSTed to /api/settings and take effect at the next transmission.

Cloudflare Access (``[web] access_*``): a request that came through the tunnel must carry a valid Access token and an
email listed in ``access_users``; then that person is signed in with their role (no second sign-in page). Without a
valid token a tunnelled request gets nothing. On the LAN the sign-in page below is the way in.

Sign-in: /login (password, and an authenticator code when ``[web] totp_file`` is set) gives a signed session cookie
(auth.py). HTTP Basic auth is off unless ``[web] basic_auth = true`` (browsers keep sending a remembered Basic
password, which would skip the sign-in page), and even then only on direct connections without TOTP: a request that
came through a proxy or tunnel (Cf-Connecting-IP / X-Forwarded-For) must use the sign-in page.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import re
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Protocol
from urllib.parse import parse_qs, urlsplit

from . import auth
from .invite import CSP as INVITE_CSP
from .invite import expired_page, invite_page
from .login import CSP as LOGIN_CSP
from .login import login_page
from .page import PAGE
from .users import qr_svg

COOKIE = "irisrf_session"

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
ASSET_FILES = {"favicon.ico": ("favicon.ico", "image/x-icon"), "icon-180.png": ("irisrf-icon-180.png", "image/png")}


# what an operator (not an admin) may change: the on/off switch and the chime-in options (for testing them)
OPERATOR_SETTINGS = {"enabled", "chime_questions", "chime_corrections", "chime_mentions", "chime_gap_min"}


class Api(Protocol):
    def state(self) -> dict: ...
    def update(self, d: dict) -> dict: ...
    def audio_path(self, name: str) -> str | None: ...
    def password(self) -> str | None: ...
    def announce_now(self) -> dict: ...

    def clock_now(self) -> dict: ...


def start(api: Api, bind: str, port: int, user: str) -> ThreadingHTTPServer:
    opt = lambda name, default=None: (getattr(api, name)() if hasattr(api, name) else default)  # noqa: E731
    sessions = auth.Sessions(auth.load_key(opt("session_key_path")))
    limiter, totp = auth.Limiter(), auth.TotpChecker()
    note = getattr(api, "log", None) or (lambda *a: None)
    access = opt("access")
    passkeys = opt("passkeys")
    users = opt("users")
    feedback = opt("feedback")
    memory = opt("memory")
    jam = opt("jam_watch")
    public_url = (opt("public_url") or "").rstrip("/")
    seen: dict[str, float] = {}   # Access users: log each one at most once an hour

    def _seen(email: str, ip: str) -> None:
        if time.time() - seen.get(email, 0) > 3600:
            seen[email] = time.time()
            note(f"web: {email} via Cloudflare Access from {ip}")

    def binding(name: str) -> str | None:
        """Mixed into a session's signature: a new password or code secret (or removing the user) signs them out."""
        if name == user:
            return f"{user}\n{api.password() or ''}\n{opt('totp_secret') or ''}"
        return users.binding(name) if users is not None else None

    def role_of(name: str) -> str | None:
        if name in (user, "demo"):
            return "admin"
        return users.role(name) if users is not None else None

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _proxied(self) -> bool:
            return bool(self.headers.get("Cf-Connecting-IP") or self.headers.get("X-Forwarded-For"))

        def _ip(self) -> str:
            if self.client_address[0] in ("127.0.0.1", "::1") and self._proxied():
                return (self.headers.get("Cf-Connecting-IP")
                        or self.headers.get("X-Forwarded-For", "").split(",")[0]).strip()[:64]
            return self.client_address[0]

        def _https(self) -> bool:
            return self.headers.get("X-Forwarded-Proto", "") == "https" or bool(self.headers.get("Cf-Connecting-IP"))

        def _who(self) -> tuple[str, str] | None:
            """(name, role) of who is asking, or None. Through the tunnel only Cloudflare Access counts."""
            if access is not None and self._proxied():
                email = access.verify(self.headers.get("Cf-Access-Jwt-Assertion", ""))
                role = access.role(email) if email else None
                if email and role:
                    _seen(email, self._ip())
                    return email, role
                if email:
                    note(f"web: {email} passed Cloudflare Access but is not in access_users: refused")
                return None
            u = self._user()
            r = role_of(u) if u else None
            return (u, r) if r else None

        def _user(self) -> str | None:
            """Who is signed in (session cookie, or Basic auth on a direct connection), or None."""
            pw = api.password()
            if pw is None:   # demo mode only: no password
                return "demo"
            c = SimpleCookie(self.headers.get("Cookie", ""))
            if COOKIE in c:
                tok = c[COOKIE].value
                b = binding(sessions.peek(tok) or "")
                u = sessions.check(tok, b) if b else None
                if u:
                    return u
            h = self.headers.get("Authorization", "")
            if h.startswith("Basic ") and opt("basic_auth", False) and not self._proxied() and not opt("totp_secret"):
                try:
                    given = base64.b64decode(h[6:]).decode(errors="replace")
                except Exception:
                    return None
                if hmac.compare_digest(given.encode(), f"{user}:{pw}".encode()):
                    return user
            return None

        def _auth(self, page: bool = False) -> bool:
            if self._who():
                return True
            if access is not None and self._proxied():
                return self._send(403, "Not authorized." if page else json.dumps({"error": "not authorized"}),
                                  "text/plain" if page else "application/json") or False
            if page:
                self._redirect("/login")
            else:
                self._send(401, json.dumps({"error": "sign in"}))
            return False

        def _same_origin(self) -> bool:
            """A browser POST must come from this site (with the SameSite cookie: no cross-site requests). Browsers
            say where a request came from in Sec-Fetch-Site; older ones only in Origin (which may be "null")."""
            site = self.headers.get("Sec-Fetch-Site")
            if site:
                return site in ("same-origin", "none")
            o = self.headers.get("Origin") or self.headers.get("Referer")
            return not o or urlsplit(o).netloc == self.headers.get("Host", "")

        def _send(self, code: int, body, ctype: str = "application/json", headers: dict | None = None) -> None:
            b = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "same-origin")   # no-referrer makes browsers send Origin: null
            if self._https():
                self.send_header("Strict-Transport-Security", "max-age=31536000")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(b)

        def _login_page(self, code: int = 200, error: str = "", name: str = "") -> None:
            pk = passkeys is not None and passkeys.count() > 0
            others = users is not None and users.count() > 0      # invited users always have a code
            self._send(code, login_page(error, bool(opt("totp_secret")) or others, name, passkey=pk,
                                        code_required=bool(opt("totp_secret"))),
                       "text/html; charset=utf-8", {"Content-Security-Policy": LOGIN_CSP})

        def _json_body(self, limit: int = 20000) -> dict:
            n = int(self.headers.get("Content-Length", "0") or 0)
            d = json.loads(self.rfile.read(min(n, limit)) or b"{}")
            if not isinstance(d, dict):
                raise ValueError("expected a JSON object")
            return d

        def _session_cookie(self, name: str) -> str:
            ck = (f"{COOKIE}={sessions.make(name, binding(name) or '')}; Path=/; HttpOnly; SameSite=Strict; "
                  f"Max-Age={auth.SESSION_S}")
            return ck + ("; Secure" if self._https() else "")

        def _passkey_login(self) -> None:
            """/login/passkey/start and /finish: a passkey stands in for the password and the code."""
            ip = self._ip()
            if passkeys is None or not passkeys.count():
                return self._send(404, json.dumps({"error": "no passkeys"}))
            wait = limiter.blocked(ip)
            if wait:
                return self._send(429, json.dumps({"error": f"Too many tries. Try again in {int(wait // 60) + 1} minutes."}))
            try:
                body = self._json_body() if self.path.endswith("/finish") else {}
            except ValueError:
                return self._send(400, json.dumps({"error": "bad request"}))
            if self.path.endswith("/start"):
                return self._send(200, json.dumps(passkeys.login_options()))
            got = passkeys.login(str(body.get("token", "")), body.get("credential"))
            who, key = got if got else (None, None)
            if not got or binding(who) is None:      # a removed user's passkey no longer signs in
                limiter.fail(ip)
                note(f"web passkey sign-in FAILED from {ip}")
                time.sleep(1.0)
                return self._send(401, json.dumps({"error": "That passkey didn't work."}))
            limiter.ok(ip)
            note(f"web sign-in: {who} with passkey {key!r} from {ip}")
            if who != user and users is not None:
                users.touch(who)
            self._send(200, json.dumps({"ok": True}), headers={"Set-Cookie": self._session_cookie(who)})

        def _invite_page(self, token: str, tunnel_sso: bool) -> None:
            if tunnel_sso:
                return self._redirect("/")
            if users is None:
                return self._send(404, "not found", "text/plain")
            ip = self._ip()
            if limiter.blocked(ip):
                return self._send(429, "Too many tries. Try again later.", "text/plain")
            inv = users.pending(token)
            hdr = {"Content-Security-Policy": INVITE_CSP}
            if inv is None:
                limiter.fail(ip)
                return self._send(410, expired_page(), "text/html; charset=utf-8", hdr)
            qr = qr_svg(auth.totp_uri(inv["totp"], "IrisRF login"))
            site = passkeys.origin if passkeys is not None else None
            self._send(200, invite_page(inv["role"], qr, inv["totp"], site), "text/html; charset=utf-8", hdr)

        def _invite_accept(self) -> None:
            ip = self._ip()
            wait = limiter.blocked(ip)
            if users is None:
                return self._send(404, json.dumps({"error": "not found"}))
            if wait:
                return self._send(429, json.dumps({"error": f"Too many tries. Try again in {int(wait // 60) + 1} minutes."}))
            try:
                b = self._json_body(4000)
                got = users.accept(str(b.get("token", "")), str(b.get("user", "")), str(b.get("password", "")),
                                   str(b.get("code", "")), totp)
            except LookupError as e:
                limiter.fail(ip)
                return self._send(410, json.dumps({"error": str(e)}))
            except PermissionError as e:
                limiter.fail(ip)
                time.sleep(1.0)
                return self._send(400, json.dumps({"error": str(e)}))
            except ValueError as e:
                return self._send(400, json.dumps({"error": str(e)}))
            note(f"web: invitation accepted: new {got['role']} {got['name']!r} from {ip}")
            self._send(200, json.dumps({"ok": True, **got}), headers={"Set-Cookie": self._session_cookie(got["name"])})

        def _users_admin(self, name: str) -> None:
            if users is None:
                return self._send(404, json.dumps({"error": "not available"}))
            try:
                b = self._json_body()
                if self.path == "/api/users/invite":
                    role = str(b.get("role", "operator"))
                    token = users.invite(role, name)
                    base = public_url or f"{'https' if self._https() else 'http'}://{self.headers.get('Host', '')}"
                    note(f"web: {name} made an invitation for a new {role}")
                    return self._send(200, json.dumps({"link": f"{base}/invite/{token}", "role": role}))
                if self.path == "/api/users/remove":
                    who = str(b.get("name", "")).lower()
                    ok = users.remove(who)
                    if ok:
                        n = passkeys.remove_user(who) if passkeys is not None else 0
                        note(f"web: user {who!r} removed by {name} (and {n} passkeys)")
                    return self._send(200 if ok else 404, json.dumps({"ok": ok}))
                if self.path == "/api/users/cancel":
                    ok = users.cancel(str(b.get("id", "")))
                    if ok:
                        note(f"web: an invitation was cancelled by {name}")
                    return self._send(200 if ok else 404, json.dumps({"ok": ok}))
            except ValueError as e:
                return self._send(400, json.dumps({"error": str(e)[:200]}))
            self._send(404, "not found", "text/plain")

        def _passkey_admin(self, name: str) -> None:
            if passkeys is None:
                return self._send(404, json.dumps({"error": "passkeys need [web] public_url (https)"}))
            try:
                body = self._json_body()
                if self.path == "/api/passkeys/start":
                    return self._send(200, json.dumps(passkeys.register_options(name)))
                if self.path == "/api/passkeys/finish":
                    got = passkeys.register(str(body.get("token", "")), body.get("credential") or {},
                                            body.get("name", ""), user=name)
                    note(f"web: passkey {got['name']!r} added by {name} from {self._ip()}")
                    return self._send(200, json.dumps(got))
                if self.path == "/api/passkeys/remove":
                    ok = passkeys.remove(str(body.get("id", "")), user=name)   # only your own
                    if ok:
                        note(f"web: a passkey was removed by {name} from {self._ip()}")
                    return self._send(200 if ok else 404, json.dumps({"ok": ok}))
            except Exception as e:
                return self._send(400, json.dumps({"error": str(e)[:200] or "that didn't work"}))
            self._send(404, "not found", "text/plain")

        def _login(self) -> None:
            ip = self._ip()
            wait = limiter.blocked(ip)
            if wait:
                return self._login_page(429, f"Too many tries. Try again in {int(wait // 60) + 1} minutes.")
            n = int(self.headers.get("Content-Length", "0") or 0)
            f = {k: v[0] for k, v in parse_qs(self.rfile.read(min(n, 4000)).decode(errors="replace")).items()}
            name, pw, code = f.get("user", "")[:64], f.get("password", "")[:256], f.get("code", "")
            real, secret = api.password(), opt("totp_secret")
            if hmac.compare_digest(name.encode(), user.encode()):
                good = real is not None and hmac.compare_digest(pw.encode(), real.encode())
                if good and secret:
                    good = totp.check(secret, code)
            elif users is not None and users.count():
                name = name.strip().lower()
                good = users.check_password(name, pw) and totp.check(users.totp_secret(name) or "", code)
                if good:
                    users.touch(name)
            else:
                good = False
            if not good:
                limiter.fail(ip)
                note(f"web sign-in FAILED for {name[:20]!r} from {ip}")
                time.sleep(1.0)
                return self._login_page(401, "That didn't work. Check the user name, password"
                                        + (" and code." if secret else "."), name)
            limiter.ok(ip)
            note(f"web sign-in: {name} ({role_of(name)}) from {ip}")
            self._redirect("/", self._session_cookie(name))

        def _route(self) -> None:
            """Match on the path alone: Cloudflare Access adds query strings (/?__cf_access_message=logged_out)."""
            self.path = urlsplit(self.path).path or "/"

        def do_GET(self):
            self._route()
            m = re.fullmatch(r"/assets/([\w.-]+)", self.path)
            if m and m.group(1) in ASSET_FILES:   # icons: no password (browsers fetch them without credentials)
                fn, ctype = ASSET_FILES[m.group(1)]
                with open(os.path.join(ASSETS, fn), "rb") as f:
                    return self._send(200, f.read(), ctype)
            tunnel_sso = access is not None and self._proxied()
            if self.path == "/login":
                if tunnel_sso:
                    return self._redirect("/")      # Cloudflare Access is the sign-in through the tunnel
                return self._login_page() if not self._user() or api.password() is None else self._redirect("/")
            if self.path.startswith("/invite/"):
                return self._invite_page(self.path.rsplit("/", 1)[-1], tunnel_sso)
            if self.path == "/logout":
                if tunnel_sso:
                    return self._redirect("/cdn-cgi/access/logout")
                return self._redirect("/login", f"{COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0")
            if not self._auth(page=self.path in ("/", "/index.html")):
                return
            if self.path in ("/", "/index.html"):
                return self._send(200, PAGE, "text/html; charset=utf-8")
            if self.path == "/api/passkeys":
                me = self._who()[0]
                return self._send(200, json.dumps({"available": passkeys is not None,
                                                   "site": passkeys.origin if passkeys else None,
                                                   "passkeys": passkeys.listing(me) if passkeys else []}))
            if self.path == "/api/feedback":
                return self._send(200, json.dumps({"available": feedback is not None,
                                                   "items": feedback.listing() if feedback else []}))
            if self.path == "/api/memory":
                if self._who()[1] != "admin":
                    return self._send(403, json.dumps({"error": "admins only"}))
                return self._send(200, json.dumps({"available": memory is not None,
                                                   "people": memory.listing() if memory else []}))
            if self.path == "/api/users":
                if self._who()[1] != "admin":
                    return self._send(403, json.dumps({"error": "admins only"}))
                return self._send(200, json.dumps({"available": users is not None, "admin": user,
                                                   **(users.listing() if users else {"users": [], "invites": []})}))
            if self.path == "/api/jam":
                return self._send(200, json.dumps(jam.history() if jam else {"days": [], "hours": [0] * 24,
                                                                              "first": None, "total": None}))
            if self.path == "/api/jam.csv":
                return self._send(200, jam.csv() if jam else "time\n", "text/csv; charset=utf-8",
                                  {"Content-Disposition": 'attachment; filename="jammer-log.csv"'})
            if self.path == "/api/state":
                name, role = self._who()
                return self._send(200, json.dumps({**api.state(), "you": {"name": name, "role": role}}))
            m = re.fullmatch(r"/audio/([\w-]+\.wav)", self.path)
            if m:
                p = api.audio_path(m.group(1))
                if p and os.path.exists(p):
                    with open(p, "rb") as f:
                        return self._send(200, f.read(), "audio/wav")
            self._send(404, "not found", "text/plain")

        def _redirect(self, where: str, cookie: str = "") -> None:
            self._send(303, b"", "text/plain", {"Location": where, **({"Set-Cookie": cookie} if cookie else {})})

        def do_POST(self):
            self._route()
            if not self._same_origin():
                return self._send(403, json.dumps({"error": "cross-site request"}))
            if self.path == "/invite/accept":
                if access is not None and self._proxied():
                    return self._send(403, json.dumps({"error": "sign in through Cloudflare Access"}))
                return self._invite_accept()
            if self.path in ("/login", "/login/passkey/start", "/login/passkey/finish"):
                if access is not None and self._proxied():
                    return self._send(403, json.dumps({"error": "sign in through Cloudflare Access"}))
                return self._login() if self.path == "/login" else self._passkey_login()
            if not self._auth():
                return
            name, role = self._who()
            if self.path.startswith("/api/passkeys/"):
                return self._passkey_admin(name)          # everyone manages their own passkeys
            if self.path == "/api/feedback/update":
                if role != "admin":
                    return self._send(403, json.dumps({"error": "admins only"}))
                if feedback is None:
                    return self._send(404, json.dumps({"error": "not available"}))
                try:
                    b = self._json_body()
                except ValueError:
                    return self._send(400, json.dumps({"error": "bad request"}))
                ok = feedback.update(str(b.get("id", "")), b.get("status"), bool(b.get("delete")))
                if ok:
                    note(f"web: request {'deleted' if b.get('delete') else 'marked ' + str(b.get('status'))} by {name}")
                return self._send(200 if ok else 404, json.dumps({"ok": ok}))
            if self.path == "/api/memory/delete":
                if role != "admin":
                    return self._send(403, json.dumps({"error": "admins only"}))
                if memory is None:
                    return self._send(404, json.dumps({"error": "not available"}))
                try:
                    b = self._json_body()
                    idx = None if b.get("index") is None else int(b["index"])
                except (ValueError, TypeError):
                    return self._send(400, json.dumps({"error": "bad request"}))
                call = str(b.get("call", ""))[:12]
                ok = memory.delete(call, idx, "profile" if b.get("what") == "profile" else "all")
                if ok:
                    note(f"web: memory of {call} {'note ' + str(idx) if idx is not None else b.get('what') or 'all'} deleted by {name}")
                return self._send(200 if ok else 404, json.dumps({"ok": ok}))
            if self.path.startswith("/api/users/"):
                if role != "admin":
                    return self._send(403, json.dumps({"error": "admins only"}))
                return self._users_admin(name)
            if self.path == "/api/jam_mark":
                if not hasattr(api, "jam_mark"):
                    return self._send(404, json.dumps({"error": "not available"}))
                return self._send(200, json.dumps(api.jam_mark(name)))
            if self.path == "/api/clock_now":
                if role != "admin":
                    return self._send(403, json.dumps({"error": "your login can only switch it on or off"}))
                note(f"web: talking clock now by {name}")
                return self._send(200, json.dumps(api.clock_now()))
            if self.path == "/api/announce_now":
                if role != "admin":
                    return self._send(403, json.dumps({"error": "your login can only switch it on or off"}))
                note(f"web: play now by {name}")
                return self._send(200, json.dumps(api.announce_now()))
            if self.path == "/api/settings":
                n = int(self.headers.get("Content-Length", "0") or 0)
                try:
                    data = json.loads(self.rfile.read(min(n, 20000)) or b"{}")
                    if role != "admin" and set(data) - OPERATOR_SETTINGS:
                        return self._send(403, json.dumps({"error": "your login can only switch it on or off and change chiming in"}))
                    if "enabled" in data:
                        note(f"web: switched {'ON' if data['enabled'] else 'OFF'} by {name}")
                    elif data:
                        note(f"web: settings changed by {name}: {', '.join(sorted(data))[:120]}")
                    return self._send(200, json.dumps(api.update(data)))
                except Exception as e:
                    return self._send(400, json.dumps({"error": str(e)[:200]}))
            self._send(404, "not found", "text/plain")

    srv = ThreadingHTTPServer((bind, port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True, name="web").start()
    return srv


class EngineApi:
    """The web page's view of a running Engine."""

    def __init__(self, engine):
        self.engine = engine

    def state(self) -> dict:
        return self.engine.web_state()

    def update(self, d: dict) -> dict:
        return self.engine.update_settings(d)

    def announce_now(self) -> dict:
        return self.engine.announce_now()

    def clock_now(self) -> dict:
        return self.engine.clock_now()

    def jam_mark(self, who: str = "") -> dict:
        return self.engine.jam_mark(who)

    def audio_path(self, name: str) -> str | None:
        name = os.path.basename(name)
        if name.startswith("ack_"):
            return os.path.join(self.engine.cfg.node.play_dir, name)
        if name.startswith("jam-"):
            return os.path.join(self.engine.cfg.data("jam"), name)
        return os.path.join(self.engine.hist_dir, name)

    def jam_watch(self):
        return getattr(self.engine, "jam", None)

    def password(self) -> str:
        from ..config import secret
        return secret(self.engine.cfg.web, "password")

    def totp_secret(self) -> str | None:
        from ..config import secret
        return secret(self.engine.cfg.web, "totp", required=False) or None

    def access(self):
        w = self.engine.cfg.web
        if not (w.access_sso and w.access_team_domain and w.access_aud and w.access_users):
            return None
        from .access import AccessVerifier
        return AccessVerifier(w.access_team_domain, w.access_aud, dict(w.access_users))

    def feedback(self):
        return getattr(self.engine, "feedback", None)

    def memory(self):
        return getattr(self.engine, "memory", None)

    def users(self):
        from .users import Users
        w = self.engine.cfg.web
        return Users(self.engine.cfg.data("users.json"), reserved=(w.user, "admin", "demo"))

    def public_url(self) -> str:
        return self.engine.cfg.web.public_url

    def passkeys(self):
        w = self.engine.cfg.web
        if not (w.passkeys and w.public_url):
            return None
        from .passkeys import Passkeys, available
        if not available():
            self.engine.log("passkeys: the webauthn package isn't installed (pip install irisrf[passkey])")
            return None
        return Passkeys(self.engine.cfg.data("passkeys.json"), w.public_url, w.user)

    def basic_auth(self) -> bool:
        return bool(self.engine.cfg.web.basic_auth)

    def session_key_path(self) -> str:
        return self.engine.cfg.data("web-session.key")

    def log(self, *a) -> None:
        self.engine.log(*a)
