"""The web page: password, state JSON, settings, icons; the demo mode."""

from __future__ import annotations

import base64
import json
import os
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
    assert s["stats"]["a"] >= 5 and s["false"] and s["callsigns"]["calls"] and len(s["sounds"]) == 13
    assert all(len(c["call"]) == 6 and c["call"][1] == "0" for c in s["callsigns"]["calls"])   # 1x4: never issued
    r = json.loads(get(url + "/api/settings", data=json.dumps({"ack_sound": "chirp"}).encode())[2])
    assert r["settings"]["ack_sound"] == "chirp"
    assert get(url + "/audio/ack_chirp.wav")[1] == "audio/wav"


def test_page_has_no_assistant_specific_text():
    from irisrf.web.page import PAGE
    for word in ("Grok", "grok"):
        assert word not in PAGE


# ---- single sign-on through Cloudflare Access --------------------------------------------------------------------

TEAM, AUD = "team.cloudflareaccess.com", "aud-tag-123"


def _b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


@pytest.fixture(scope="module")
def cf_keys():
    rsa = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.rsa")
    good, other = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))
    n = good.public_key().public_numbers()
    jwks = {"keys": [{"kty": "RSA", "kid": "k1", "alg": "RS256",
                      "n": _b64u(n.n.to_bytes((n.n.bit_length() + 7) // 8, "big")), "e": _b64u(n.e.to_bytes(3, "big"))}]}
    return good, other, jwks


def cf_token(key, email="op@example.com", aud=AUD, iss="https://" + TEAM, exp=None, kid="k1", alg="RS256"):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    h = _b64u(json.dumps({"alg": alg, "kid": kid}).encode())
    p = _b64u(json.dumps({"aud": [aud], "iss": iss, "email": email, "exp": exp or time.time() + 300,
                          "iat": time.time()}).encode())
    sig = key.sign(f"{h}.{p}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{h}.{p}.{_b64u(sig)}"


def make_verifier(jwks, users=None):
    from irisrf.web.access import AccessVerifier
    return AccessVerifier(TEAM, AUD, users or {"boss@example.com": "admin", "op@example.com": "operator"},
                          fetch=lambda url: jwks)


def test_access_verifier_accepts_only_good_tokens(cf_keys):
    good, other, jwks = cf_keys
    v = make_verifier(jwks)
    assert v.verify(cf_token(good)) == "op@example.com"
    assert v.verify(cf_token(other)) is None                       # signed by someone else
    assert v.verify(cf_token(good, aud="another-app")) is None
    assert v.verify(cf_token(good, iss="https://evil.cloudflareaccess.com")) is None
    assert v.verify(cf_token(good, exp=time.time() - 600)) is None  # expired
    assert v.verify(cf_token(good, kid="nope")) is None
    h, p, s = cf_token(good).split(".")
    assert v.verify(f"{_b64u(json.dumps({'alg': 'none', 'kid': 'k1'}).encode())}.{p}.") is None
    tampered = _b64u(json.dumps({"aud": [AUD], "iss": "https://" + TEAM, "email": "boss@example.com",
                                 "exp": time.time() + 300}).encode())
    assert v.verify(f"{h}.{tampered}.{s}") is None                 # someone else's email, same signature
    assert v.verify("") is None and v.verify("garbage") is None
    assert v.role("OP@example.com") == "operator" and v.role("stranger@example.com") is None
    with pytest.raises(ValueError):
        make_verifier(jwks, {"x@example.com": "root"})


class SsoApi(TotpApi):
    def __init__(self, src, verifier):
        super().__init__(src)
        self._v = verifier

    def access(self):
        return self._v


def test_tunnel_requests_sign_in_through_access_with_roles(server, cf_keys):
    good, other, jwks = cf_keys
    url = server(SsoApi(DemoSource(), make_verifier(jwks)))
    cf = {"Cf-Connecting-IP": "203.0.113.7", "X-Forwarded-Proto": "https"}

    # no token, a forged token, or a valid token for someone not on the list: nothing
    for h in ({}, {"Cf-Access-Jwt-Assertion": cf_token(other)},
              {"Cf-Access-Jwt-Assertion": cf_token(good, email="stranger@example.com")}):
        assert raw(url + "/api/state", headers={**cf, **h})[0] == 403
        assert raw(url + "/", headers={**cf, **h})[0] == 403
    # the sign-in page and its password are not a way in through the tunnel
    assert raw(url + "/login", headers=cf)[0] == 303
    assert sign_in(url, code="000000", headers={**cf, "Sec-Fetch-Site": "same-origin"})[0] == 403

    admin = {**cf, "Cf-Access-Jwt-Assertion": cf_token(good, email="boss@example.com"), "Sec-Fetch-Site": "same-origin"}
    st, _, body = raw(url + "/api/state", headers=admin)
    assert st == 200 and json.loads(body)["you"] == {"name": "boss@example.com", "role": "admin"}
    assert raw(url + "/", headers=admin)[0] == 200
    assert raw(url + "/api/settings", json.dumps({"rate_max": 9}).encode(), admin)[0] == 200

    op = {**cf, "Cf-Access-Jwt-Assertion": cf_token(good), "Sec-Fetch-Site": "same-origin"}
    st, _, body = raw(url + "/api/state", headers=op)
    assert st == 200 and json.loads(body)["you"]["role"] == "operator"
    assert raw(url + "/api/settings", json.dumps({"enabled": False}).encode(), op)[0] == 200    # the off switch
    assert raw(url + "/api/settings", json.dumps({"rate_max": 1}).encode(), op)[0] == 403
    assert raw(url + "/api/settings", json.dumps({"chime_questions": True}).encode(), op)[0] == 200   # testing chime-ins
    assert raw(url + "/api/settings", json.dumps({"chime_mentions": True, "tx_gain": 2}).encode(), op)[0] == 403
    assert raw(url + "/api/settings", json.dumps({"enabled": True, "voice": "x"}).encode(), op)[0] == 403
    assert raw(url + "/api/announce_now", b"", op)[0] == 403
    assert raw(url + "/logout", headers=op)[2] == b"" and \
        raw(url + "/logout", headers=op)[1]["Location"] == "/cdn-cgi/access/logout"


def test_lan_still_uses_the_sign_in_page_when_access_is_on(server, cf_keys, monkeypatch):
    monkeypatch.setattr(web.time, "sleep", lambda s: None)
    good, _, jwks = cf_keys
    url = server(SsoApi(DemoSource(), make_verifier(jwks)))
    # a token sent straight to the LAN port is ignored: there the password and code are the way in
    assert raw(url + "/api/state", headers={"Cf-Access-Jwt-Assertion": cf_token(good)})[0] == 401
    st, h, _ = raw(url + "/login")
    assert st == 200


def test_query_strings_do_not_break_routing(server, cf_keys):
    good, _, jwks = cf_keys
    url = server(SsoApi(DemoSource(), make_verifier(jwks)))
    h = {"Cf-Connecting-IP": "203.0.113.7", "Cf-Access-Jwt-Assertion": cf_token(good, email="boss@example.com")}
    st, _, body = raw(url + "/?__cf_access_message=logged_out", headers=h)   # where Access lands after sign-in/out
    assert st == 200 and b"<title>IrisRF</title>" in body
    assert raw(url + "/api/state?x=1", headers=h)[0] == 200


# ---- passkeys (WebAuthn), with a software authenticator ----------------------------------------------------------

SITE = "https://iris.example.org"


class SoftAuthenticator:
    """A P-256 passkey that makes real WebAuthn responses, the way a phone or a security key would."""

    def __init__(self, rp_id="iris.example.org", origin=SITE):
        import os as _os

        from cryptography.hazmat.primitives.asymmetric import ec
        self.key, self.id, self.rp_id, self.origin, self.count = ec.generate_private_key(ec.SECP256R1()), _os.urandom(16), rp_id, origin, 0

    def _client(self, kind, challenge_b64u, origin=None):
        return json.dumps({"type": kind, "challenge": challenge_b64u, "origin": origin or self.origin,
                           "crossOrigin": False}).encode()

    def create(self, options, origin=None):
        import hashlib

        import cbor2
        n = self.key.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})
        auth = (hashlib.sha256(self.rp_id.encode()).digest() + bytes([0x45]) + (0).to_bytes(4, "big") + bytes(16)
                + len(self.id).to_bytes(2, "big") + self.id + cose)
        att = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth})
        return {"id": _b64u(self.id), "rawId": _b64u(self.id), "type": "public-key", "clientExtensionResults": {},
                "response": {"clientDataJSON": _b64u(self._client("webauthn.create", options["challenge"], origin)),
                             "attestationObject": _b64u(att), "transports": ["internal"]}}

    def get(self, options, origin=None, uv=True):
        import hashlib

        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        self.count += 1
        auth = hashlib.sha256(self.rp_id.encode()).digest() + bytes([0x05 if uv else 0x01]) + self.count.to_bytes(4, "big")
        cd = self._client("webauthn.get", options["challenge"], origin)
        sig = self.key.sign(auth + hashlib.sha256(cd).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": _b64u(self.id), "rawId": _b64u(self.id), "type": "public-key", "clientExtensionResults": {},
                "response": {"clientDataJSON": _b64u(cd), "authenticatorData": _b64u(auth), "signature": _b64u(sig),
                             "userHandle": None}}


def test_passkeys_register_and_sign_in(tmp_path):
    pytest.importorskip("webauthn")
    from irisrf.web.passkeys import Passkeys
    pk, dev = Passkeys(str(tmp_path / "passkeys.json"), SITE, "admin"), SoftAuthenticator()
    o = pk.register_options()
    assert o["options"]["rp"]["id"] == "iris.example.org"
    got = pk.register(o["token"], dev.create(o["options"]), "Phone")
    assert got["name"] == "Phone" and pk.count() == 1 and (os.stat(tmp_path / "passkeys.json").st_mode & 0o077) == 0
    o = pk.register_options()
    with pytest.raises(ValueError):
        pk.register("not-a-token", dev.create(o["options"]), "x")              # challenges are server-side only

    o = pk.login_options()
    assert pk.login(o["token"], dev.get(o["options"])) == ("admin", "Phone")
    assert pk.login(o["token"], dev.get(o["options"])) is None                # a challenge works once
    o = pk.login_options()
    assert pk.login(o["token"], dev.get(o["options"], origin="https://evil.example.com")) is None   # phishing site
    o = pk.login_options()
    assert pk.login(o["token"], dev.get(o["options"], uv=False)) is None     # no fingerprint / PIN
    o = pk.login_options()
    assert pk.login(o["token"], SoftAuthenticator().get(o["options"])) is None   # a passkey we don't know
    o = pk.login_options()
    bad = dev.get(o["options"])
    bad["response"]["signature"] = _b64u(b"\x30\x06\x02\x01\x01\x02\x01\x01")
    assert pk.login(o["token"], bad) is None
    assert pk.listing()[0]["last_used"] and pk.remove(pk.listing()[0]["id"]) and pk.count() == 0
    with pytest.raises(ValueError):
        Passkeys(str(tmp_path / "p.json"), "http://192.168.1.5:8090", "admin")   # passkeys need https


class PasskeyApi(TotpApi):
    def __init__(self, src, store):
        super().__init__(src)
        self._pk = store

    def passkeys(self):
        return self._pk


def test_passkey_sign_in_through_the_page(server, tmp_path, monkeypatch):
    pytest.importorskip("webauthn")
    monkeypatch.setattr(web.time, "sleep", lambda s: None)
    from irisrf.web.passkeys import Passkeys
    store, dev = Passkeys(str(tmp_path / "passkeys.json"), SITE, "admin"), SoftAuthenticator()
    url = server(PasskeyApi(DemoSource(), store))
    tunnel = {"Cf-Connecting-IP": "203.0.113.7", "X-Forwarded-Proto": "https", "Sec-Fetch-Site": "same-origin"}
    assert b"Sign in with a passkey" not in raw(url + "/login", headers=tunnel)[2]      # none yet: no button
    assert raw(url + "/api/passkeys/start", b"{}", tunnel)[0] == 401                       # adding needs a sign-in
    assert raw(url + "/login/passkey/start", b"{}", tunnel)[0] == 404

    # signed in with the password and code, add a passkey
    code = auth.totp(TotpApi.SECRET, int(time.time() // 30))
    st, h, _ = sign_in(url, code=code, headers=tunnel)
    assert st == 303
    cookie = {**tunnel, "Cookie": h["Set-Cookie"].split(";")[0]}
    j = json.loads(raw(url + "/api/passkeys/start", b"{}", cookie)[2])
    body = json.dumps({"token": j["token"], "name": "MacBook", "credential": dev.create(j["options"])}).encode()
    assert raw(url + "/api/passkeys/finish", body, {**cookie, "Content-Type": "application/json"})[0] == 200
    listed = json.loads(raw(url + "/api/passkeys", headers=cookie)[2])
    assert listed["available"] and listed["site"] == SITE and listed["passkeys"][0]["name"] == "MacBook"

    # now the sign-in page offers it, and it signs in without the password or code
    assert b"Sign in with a passkey" in raw(url + "/login", headers=tunnel)[2]
    j = json.loads(raw(url + "/login/passkey/start", b"{}", tunnel)[2])
    body = json.dumps({"token": j["token"], "credential": dev.get(j["options"])}).encode()
    st, h, _ = raw(url + "/login/passkey/finish", body, {**tunnel, "Content-Type": "application/json"})
    assert st == 200 and "Secure" in h["Set-Cookie"] and "HttpOnly" in h["Set-Cookie"]
    assert raw(url + "/api/state", headers={**tunnel, "Cookie": h["Set-Cookie"].split(";")[0]})[0] == 200
    # a forged one counts as a failed sign-in
    j = json.loads(raw(url + "/login/passkey/start", b"{}", tunnel)[2])
    body = json.dumps({"token": j["token"], "credential": SoftAuthenticator().get(j["options"])}).encode()
    assert raw(url + "/login/passkey/finish", body, {**tunnel, "Content-Type": "application/json"})[0] == 401
    # a cross-site page can't start one
    assert raw(url + "/login/passkey/start", b"{}", {**tunnel, "Sec-Fetch-Site": "cross-site"})[0] == 403


# ---- invited users ----------------------------------------------------------------------------------------------

class UsersApi(PasskeyApi):
    def __init__(self, src, store, users, public=SITE):
        super().__init__(src, store)
        self._users, self._public = users, public

    def users(self):
        return self._users

    def public_url(self):
        return self._public


def _admin_cookie(url, headers):
    st, h, _ = sign_in(url, code=auth.totp(TotpApi.SECRET, int(time.time() // 30)), headers=headers)
    assert st == 303
    return {**headers, "Cookie": h["Set-Cookie"].split(";")[0], "Content-Type": "application/json"}


def test_invite_an_operator_end_to_end(server, tmp_path, monkeypatch):
    pytest.importorskip("webauthn")
    pytest.importorskip("segno")
    monkeypatch.setattr(web.time, "sleep", lambda s: None)
    from irisrf.web.passkeys import Passkeys
    from irisrf.web.users import Users
    store = Passkeys(str(tmp_path / "passkeys.json"), SITE, "admin")
    people = Users(str(tmp_path / "users.json"), reserved=("admin", "demo"))
    url = server(UsersApi(DemoSource(), store, people))
    t = {"Cf-Connecting-IP": "203.0.113.7", "X-Forwarded-Proto": "https", "Sec-Fetch-Site": "same-origin"}
    admin = _admin_cookie(url, t)

    # the admin makes a link (for the public address), only admins can
    j = json.loads(raw(url + "/api/users/invite", b'{"role": "operator"}', admin)[2])
    assert j["link"].startswith(SITE + "/invite/") and j["role"] == "operator"
    token = j["link"].rsplit("/", 1)[1]
    assert token not in (tmp_path / "users.json").read_text()                      # only its hash is kept
    assert (os.stat(tmp_path / "users.json").st_mode & 0o077) == 0
    st, h, page = raw(url + "/invite/" + token, headers=t)
    assert st == 200 and b"Set up your IrisRF login" in page and b"data:image/svg+xml;base64," in page
    assert "script-src 'sha256-" in h["Content-Security-Policy"]
    assert raw(url + "/invite/not-a-real-token", headers=t)[0] == 410

    secret = people.pending(token)["totp"]
    acc = lambda **kw: raw(url + "/invite/accept", json.dumps({"token": token, **kw}).encode(),  # noqa: E731
                           {**t, "Content-Type": "application/json"})
    good = auth.totp(secret, int(time.time() // 30))
    assert acc(user="admin", password="x" * 12, code=good)[0] == 400                 # the station login's name
    assert acc(user="k1abc", password="short", code=good)[0] == 400
    assert acc(user="k1abc", password="correct horse battery", code="000000")[0] == 400
    st, h, body = acc(user="K1ABC", password="correct horse battery", code=good)
    assert st == 200 and json.loads(body) == {"ok": True, "name": "k1abc", "role": "operator"}
    op = {**t, "Cookie": h["Set-Cookie"].split(";")[0], "Content-Type": "application/json"}
    assert acc(user="k1abc2", password="correct horse battery", code=good)[0] == 410  # works once
    assert raw(url + "/invite/" + token, headers=t)[0] == 410

    # the operator: the page and the switch, nothing else; their own passkey
    st, _, body = raw(url + "/api/state", headers=op)
    assert st == 200 and json.loads(body)["you"] == {"name": "k1abc", "role": "operator"}
    assert raw(url + "/api/settings", b'{"enabled": false}', op)[0] == 200
    assert raw(url + "/api/settings", b'{"rate_max": 3}', op)[0] == 403
    assert raw(url + "/api/users/invite", b'{"role": "admin"}', op)[0] == 403
    assert raw(url + "/api/users", headers=op)[0] == 403
    dev = SoftAuthenticator()
    j = json.loads(raw(url + "/api/passkeys/start", b"{}", op)[2])
    body = json.dumps({"token": j["token"], "name": "Pixel", "credential": dev.create(j["options"])}).encode()
    assert raw(url + "/api/passkeys/finish", body, op)[0] == 200
    assert [p["name"] for p in json.loads(raw(url + "/api/passkeys", headers=op)[2])["passkeys"]] == ["Pixel"]
    assert json.loads(raw(url + "/api/passkeys", headers=admin)[2])["passkeys"] == []   # each sees their own

    # signing in later: password + code, or the passkey, as themselves
    code2 = auth.totp(secret, int(time.time() // 30) + 1)
    f = urllib.parse.urlencode({"user": "k1abc", "password": "correct horse battery", "code": code2}).encode()
    assert raw(url + "/login", f, t)[0] == 303
    f = urllib.parse.urlencode({"user": "k1abc", "password": "wrong password!!", "code": code2}).encode()
    assert raw(url + "/login", f, t)[0] == 401
    j = json.loads(raw(url + "/login/passkey/start", b"{}", t)[2])
    st, h, _ = raw(url + "/login/passkey/finish", json.dumps({"token": j["token"], "credential": dev.get(j["options"])}).encode(),
                   {**t, "Content-Type": "application/json"})
    assert st == 200
    viap = {**t, "Cookie": h["Set-Cookie"].split(";")[0]}
    assert json.loads(raw(url + "/api/state", headers=viap)[2])["you"]["name"] == "k1abc"

    # the admin sees them and removes them: their sessions and passkey stop working at once
    listed = json.loads(raw(url + "/api/users", headers=admin)[2])
    assert [u["name"] for u in listed["users"]] == ["k1abc"] and listed["invites"] == []
    assert raw(url + "/api/users/remove", b'{"name": "k1abc"}', admin)[0] == 200
    assert raw(url + "/api/state", headers=op)[0] == 401 and raw(url + "/api/state", headers=viap)[0] == 401
    j = json.loads(raw(url + "/login/passkey/start", b"{}", t)[2]) if store.count() else None
    assert store.count() == 0 and j is None

    # an open invitation can be cancelled
    j = json.loads(raw(url + "/api/users/invite", b'{"role": "operator"}', admin)[2])
    inv = json.loads(raw(url + "/api/users", headers=admin)[2])["invites"][0]
    assert raw(url + "/api/users/cancel", json.dumps({"id": inv["id"]}).encode(), admin)[0] == 200
    assert raw(url + "/invite/" + j["link"].rsplit("/", 1)[1], headers=t)[0] == 410


def test_requests_list_for_everyone_changes_for_admins(server, tmp_path, cf_keys):
    from irisrf.feedback import FeedbackBox
    good, _, jwks = cf_keys
    box = FeedbackBox(str(tmp_path / "feedback.jsonl"))
    box.add("You cut me off earlier", "KC1ABC")

    class Api(SsoApi):
        def feedback(self):
            return box
    url = server(Api(DemoSource(), make_verifier(jwks)))
    cf = {"Cf-Connecting-IP": "203.0.113.7", "Sec-Fetch-Site": "same-origin", "Content-Type": "application/json"}
    op = {**cf, "Cf-Access-Jwt-Assertion": cf_token(good)}
    admin = {**cf, "Cf-Access-Jwt-Assertion": cf_token(good, email="boss@example.com")}
    items = json.loads(raw(url + "/api/feedback", headers=op)[2])["items"]
    assert items[0]["text"] == "You cut me off earlier" and items[0]["callsign"] == "KC1ABC"
    body = json.dumps({"id": items[0]["id"], "status": "done"}).encode()
    assert raw(url + "/api/feedback/update", body, op)[0] == 403
    assert raw(url + "/api/feedback/update", body, admin)[0] == 200 and box.listing()[0]["status"] == "done"
    assert raw(url + "/api/feedback", headers={"Cf-Connecting-IP": "203.0.113.7"})[0] == 403   # not signed in
