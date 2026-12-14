"""The web page: password, state JSON, settings, icons; the demo mode."""

from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

from irisrf import web
from irisrf.demo import DemoApi, DemoSource
from irisrf.web import auth


class PwApi(DemoApi):
    def password(self):
        return "s3cret"


class BasicApi(PwApi):
    def basic_auth(self):
        return True


def get(url, auth=None, data=None):
    req = urllib.request.Request(url, data=data)
    if auth:
        req.add_header("Authorization", "Basic " + base64.b64encode(auth.encode()).decode())
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, r.headers.get("Content-Type"), r.read()


@pytest.fixture
def server():
    srvs = []

    def make(api, user="admin"):
        s = web.start(api, "127.0.0.1", 0, user)
        srvs.append(s)
        return f"http://127.0.0.1:{s.server_address[1]}"
    yield make
    for s in srvs:
        s.shutdown()


def test_password_required(server):
    url = server(BasicApi(DemoSource()))
    status, ctype, body = get(url + "/")                       # not signed in: sent to the sign-in page
    assert status == 200 and b"Sign in to" in body and b"<title>IrisRF</title>" not in body
    with pytest.raises(urllib.error.HTTPError) as e:
        get(url + "/api/state")
    assert e.value.code == 401
    with pytest.raises(urllib.error.HTTPError):
        get(url + "/api/state", auth="admin:wrong")
    status, ctype, body = get(url + "/", auth="admin:s3cret")  # Basic auth: direct connections (scripts)
    assert status == 200 and b"<title>IrisRF</title>" in body
    assert get(url + "/assets/favicon.ico")[0] == 200          # icons need no password
    assert get(url + "/assets/icon-180.png")[1] == "image/png"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def raw(url, data=None, headers=None):
    """(status, headers, body) without following redirects or raising on errors."""
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=5) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def sign_in(url, password="s3cret", code=None, headers=None):
    f = {"user": "admin", "password": password, **({"code": code} if code else {})}
    return raw(url + "/login", urllib.parse.urlencode(f).encode(), headers)


def test_sign_in_page_session_and_sign_out(server, monkeypatch):
    monkeypatch.setattr(web.time, "sleep", lambda s: None)
    url = server(PwApi(DemoSource()))
    st, h, body = raw(url + "/login")
    assert st == 200 and "script-src 'sha256-" in h["Content-Security-Policy"] and h["X-Frame-Options"] == "DENY"
    assert b"Authenticator code" not in body                      # no TOTP configured
    st, h, _ = sign_in(url)
    assert st == 303 and h["Location"] == "/"
    ck = h["Set-Cookie"]
    assert "HttpOnly" in ck and "SameSite=Strict" in ck and "Secure" not in ck   # plain http on the LAN
    cookie = ck.split(";")[0]
    assert raw(url + "/api/state", headers={"Cookie": cookie})[0] == 200
    name, token = cookie.split("=", 1)
    assert raw(url + "/api/state", headers={"Cookie": f"{name}={token[:-2]}xx"})[0] == 401   # tampered
    st, h, _ = raw(url + "/logout", headers={"Cookie": cookie})
    assert st == 303 and "Max-Age=0" in h["Set-Cookie"]
    st, _, body = sign_in(url, "wrong")
    assert st == 401 and b"didn&#x27;t work" in body


def test_through_a_tunnel_cookie_is_secure_and_basic_auth_is_refused(server, monkeypatch):
    monkeypatch.setattr(web.time, "sleep", lambda s: None)
    url = server(BasicApi(DemoSource()))
    cf = {"Cf-Connecting-IP": "203.0.113.7", "X-Forwarded-Proto": "https"}
    basic = "Basic " + base64.b64encode(b"admin:s3cret").decode()
    assert raw(url + "/api/state", headers={**cf, "Authorization": basic})[0] == 401
    st, h, _ = sign_in(url, headers=cf)
    assert st == 303 and "; Secure" in h["Set-Cookie"] and "Strict-Transport-Security" in h


def test_basic_auth_is_off_by_default(server):
    url = server(PwApi(DemoSource()))
    basic = "Basic " + base64.b64encode(b"admin:s3cret").decode()
    assert raw(url + "/api/state", headers={"Authorization": basic})[0] == 401   # a remembered browser password
    st, h, _ = raw(url + "/", headers={"Authorization": basic})
    assert st == 303 and h["Location"] == "/login"


def test_lockout_after_five_failures(server, monkeypatch):
    monkeypatch.setattr(web.time, "sleep", lambda s: None)
    url = server(PwApi(DemoSource()))
    cf = {"Cf-Connecting-IP": "198.51.100.9"}
    for _ in range(5):
        assert sign_in(url, "nope", headers=cf)[0] == 401
    assert sign_in(url, headers=cf)[0] == 429                       # even the right password, for 15 minutes
    assert sign_in(url, headers={"Cf-Connecting-IP": "198.51.100.10"})[0] == 303   # another address is fine


def test_cross_site_post_is_refused(server, monkeypatch):
    monkeypatch.setattr(web.time, "sleep", lambda s: None)
    url = server(PwApi(DemoSource()))
    st, _, _ = raw(url + "/api/settings", b"{}", {"Origin": "https://evil.example", "Content-Type": "application/json"})
    assert st == 403
    assert raw(url + "/api/settings", b"{}", {"Sec-Fetch-Site": "cross-site"})[0] == 403
    # a browser signing in on the page itself: Sec-Fetch-Site same-origin, and Origin may even be "null"
    assert sign_in(url, headers={"Sec-Fetch-Site": "same-origin", "Origin": "null"})[0] == 303


class TotpApi(PwApi):
    SECRET = auth.new_totp_secret()

    def totp_secret(self):
        return self.SECRET


def test_totp_is_required_and_codes_work_once(server, monkeypatch):
    monkeypatch.setattr(web.time, "sleep", lambda s: None)
    url = server(TotpApi(DemoSource()))
    assert b"Authenticator code" in raw(url + "/login")[2]
    assert raw(url + "/api/state", headers={"Authorization": "Basic " + base64.b64encode(b"admin:s3cret").decode()})[0] == 401
    assert sign_in(url)[0] == 401                                   # password alone is not enough
    code = auth.totp(TotpApi.SECRET, int(time.time() // 30))
    assert sign_in(url, code=code)[0] == 303
    assert sign_in(url, code=code)[0] == 401                        # the same code can't be used twice


def test_totp_matches_rfc6238():
    secret = base64.b32encode(b"12345678901234567890").decode()     # RFC 6238 test key, SHA-1
    assert auth.totp(secret, 59 // 30) == "287082" and auth.totp(secret, 1111111109 // 30) == "081804"


def test_demo_state_and_settings(server):
    url = server(DemoApi(DemoSource()))
    s = json.loads(get(url + "/api/state")[2])
    assert s["callsign"] == "N0CALL" and s["name"] == "Iris" and len(s["hours"]) == 24
    assert s["stats"]["a"] >= 5 and s["false"] and s["callsigns"]["calls"] and len(s["sounds"]) == 12
    assert all(len(c["call"]) == 6 and c["call"][1] == "0" for c in s["callsigns"]["calls"])   # 1x4: never issued
    r = json.loads(get(url + "/api/settings", data=json.dumps({"ack_sound": "chirp"}).encode())[2])
    assert r["settings"]["ack_sound"] == "chirp"
    assert get(url + "/audio/ack_chirp.wav")[1] == "audio/wav"


def test_page_has_no_assistant_specific_text():
    from irisrf.web.page import PAGE
    for word in ("Grok", "grok"):
        assert word not in PAGE
