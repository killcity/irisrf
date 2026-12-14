"""The password-protected web page (stdlib http.server). Meant for the LAN only: see SECURITY.md.

The page polls /api/state every 2 s; settings are POSTed to /api/settings and take effect at the next transmission.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Protocol

from .page import PAGE

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
ASSET_FILES = {"favicon.ico": ("favicon.ico", "image/x-icon"), "icon-180.png": ("irisrf-icon-180.png", "image/png")}


class Api(Protocol):
    def state(self) -> dict: ...
    def update(self, d: dict) -> dict: ...
    def audio_path(self, name: str) -> str | None: ...
    def password(self) -> str | None: ...
    def announce_now(self) -> dict: ...


def start(api: Api, bind: str, port: int, user: str) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _auth(self) -> bool:
            pw = api.password()
            if pw is None:   # demo mode only: no password
                return True
            h = self.headers.get("Authorization", "")
            given = base64.b64decode(h[6:]).decode(errors="replace") if h.startswith("Basic ") else ""
            if not hmac.compare_digest(given.encode(), f"{user}:{pw}".encode()):
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="IrisRF"')
                self.end_headers()
                return False
            return True

        def _send(self, code: int, body, ctype: str = "application/json") -> None:
            b = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            m = re.fullmatch(r"/assets/([\w.-]+)", self.path)
            if m and m.group(1) in ASSET_FILES:   # icons: no password (browsers fetch them without credentials)
                fn, ctype = ASSET_FILES[m.group(1)]
                with open(os.path.join(ASSETS, fn), "rb") as f:
                    return self._send(200, f.read(), ctype)
            if not self._auth():
                return
            if self.path in ("/", "/index.html"):
                return self._send(200, PAGE, "text/html; charset=utf-8")
            if self.path == "/api/state":
                return self._send(200, json.dumps(api.state()))
            m = re.fullmatch(r"/audio/([\w-]+\.wav)", self.path)
            if m:
                p = api.audio_path(m.group(1))
                if p and os.path.exists(p):
                    with open(p, "rb") as f:
                        return self._send(200, f.read(), "audio/wav")
            self._send(404, "not found", "text/plain")

        def do_POST(self):
            if not self._auth():
                return
            if self.path == "/api/announce_now":
                return self._send(200, json.dumps(api.announce_now()))
            if self.path == "/api/settings":
                n = int(self.headers.get("Content-Length", "0") or 0)
                try:
                    data = json.loads(self.rfile.read(min(n, 20000)) or b"{}")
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

    def audio_path(self, name: str) -> str | None:
        name = os.path.basename(name)
        if name.startswith("ack_"):
            return os.path.join(self.engine.cfg.node.play_dir, name)
        return os.path.join(self.engine.hist_dir, name)

    def password(self) -> str:
        from ..config import secret
        return secret(self.engine.cfg.web, "password")
