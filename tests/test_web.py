"""The web page: password, state JSON, settings, icons; the demo mode."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request

import pytest

from irisrf import web
from irisrf.demo import DemoApi, DemoSource


class PwApi(DemoApi):
    def password(self):
        return "s3cret"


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
    url = server(PwApi(DemoSource()))
    with pytest.raises(urllib.error.HTTPError) as e:
        get(url + "/")
    assert e.value.code == 401
    with pytest.raises(urllib.error.HTTPError):
        get(url + "/api/state", auth="admin:wrong")
    status, ctype, body = get(url + "/", auth="admin:s3cret")
    assert status == 200 and b"<title>IrisRF</title>" in body
    assert get(url + "/assets/favicon.ico")[0] == 200          # icons need no password
    assert get(url + "/assets/icon-180.png")[1] == "image/png"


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
