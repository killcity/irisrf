"""On-air hours, the rate limit default, the station settings, the name on the web page and the usage meter."""

from __future__ import annotations

import json
import os
import stat
import threading
import time

import numpy as np
import pytest
from conftest import tone
from test_engine import FakeBackend, FakeTranscriber, FakeWake, last_rec, make, transmission  # noqa: F401

from irisrf import config, usage
from irisrf.audio import RATE, spell_out
from irisrf.backends.base import Answer, AskContext
from irisrf.backends.http import HttpError
from irisrf.web.page import PAGE


# ---------------------------------------------------------------- on-air hours
def off_air(eng):
    eng.settings.update(on_air_days=[])   # no day is on the air


def test_default_on_air_hours():
    c = config.Config()
    assert c.on_air.windows == [["07:00", "22:00"]] and c.on_air.days == [0, 1, 2, 3, 4, 5, 6]


def test_outside_hours_no_answer_no_chirp(make, tmp_path):  # noqa: F811
    eng = make()
    off_air(eng)
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "outside hours"
    assert eng.ami.played == [] and eng.backend.asked == []          # not even the backend was asked


def test_outside_hours_no_follow_up(make, tmp_path):  # noqa: F811
    eng = make(follow_s=30)
    eng.settings["follow_s"] = 30
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "answered"
    off_air(eng)
    eng.wake = FakeWake(hit=False)
    eng.conv["played"] = 0.0
    key2, p2 = transmission(tmp_path, offset=-2.0)
    eng.handle([p2], key2)
    assert last_rec(eng)["result"] == "outside hours" and len(eng.backend.asked) == 1


def test_outside_hours_no_rescue(make, tmp_path):  # noqa: F811
    eng = make()
    off_air(eng)
    key, p = transmission(tmp_path)
    with open(p, "rb") as f:
        eng.rescue(key, "hey iris what time is it", f.read())
    assert eng.backend.asked == [] and eng.ami.played == []


def test_outside_hours_no_self_introduction_but_play_now(make):  # noqa: F811
    eng = make()
    off_air(eng)
    eng.settings.update(announce=True, announce_every_min=15, announce_quiet_min=3)
    now = time.time()
    eng._announce["last"] = now - 7200
    assert not eng.maybe_announce(now)
    eng.announce_now()                                             # "Play now" ignores the hours
    assert eng.maybe_announce(now) and eng.ami.played[-1] == "reply"


def test_on_air_settings_persist(make, tmp_path):  # noqa: F811
    eng = make()
    eng.update_settings({"on_air_windows": [["22:00", "06:00"]], "on_air_days": [4, 5]})
    again = make()
    assert again.settings["on_air_windows"] == [["22:00", "06:00"]] and again.settings["on_air_days"] == [4, 5]


# ---------------------------------------------------------------- rate limit default
def test_rate_limit_default_is_generous(make):  # noqa: F811
    c = config.Config()
    assert (c.limits.rate_max, c.limits.rate_window_s) == (15, 600.0)
    assert make().settings["rate_max"] == 15


# ---------------------------------------------------------------- station
def test_spell_out_says_stroke():
    assert spell_out("N0CALL") == "N 0 C A L L."
    assert spell_out("n0call/m") == "N 0 C A L L stroke M."


class SpeakLog(FakeBackend):
    def __init__(self):
        super().__init__()
        self.spoken = []

    def speak(self, text):
        self.spoken.append(text)
        return super().speak(text)


def test_station_settings_validated_and_used(make, tmp_path):  # noqa: F811
    eng = make(backend=SpeakLog())
    eng.update_settings({"station_call": " n0call/p ", "owner_call": "k0test", "owner_name": "Sam\nExample"})
    st = eng.settings
    assert (st["station_call"], st["owner_call"], st["owner_name"]) == ("N0CALL/P", "K0TEST", "Sam Example")
    assert "N 0 C A L L stroke P." in eng.backend.spoken             # the new spoken ID was made right away
    with pytest.raises(ValueError):
        eng.update_settings({"station_call": "hello"})
    assert eng.settings["station_call"] == "N0CALL/P"
    text = eng.instructions()
    assert "callsign is N0CALL/P" in text and "K0TEST (Sam Example)" in text
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert "K0TEST (Sam Example)" in eng.backend.asked[-1].instructions   # in each session's instructions
    eng.update_settings({"id_style": "cw"})
    assert eng.id_file() == "id_cw_n0call_p_22_750.wav" and os.path.exists(eng._play(eng.id_file()))
    again = make(backend=SpeakLog())
    assert again.settings["owner_call"] == "K0TEST"                   # persisted in settings.json


def test_station_defaults_from_config(make):  # noqa: F811
    eng = make()
    assert eng.settings["station_call"] == "N0CALL" and eng.settings["owner_call"] == "N0CALL"


# ---------------------------------------------------------------- the name on the web page
def test_page_has_no_hardcoded_name():
    script = PAGE.split("<script>")[1]
    assert "Hey Iris" not in PAGE and "Iris" not in script.replace("IrisRF", "")
    assert "Outside the on-air hours" in PAGE and "the off switch is on" in PAGE


def test_web_state_names_and_status(make):  # noqa: F811
    eng = make()
    eng.cfg.assistant.name = "Nova"
    eng.cfg.wake.phrases = ["Hey Iris", "Hey Nova"]
    s = eng.web_state()
    assert s["name"] == "Nova" and s["wake_phrase"] == "Hey Nova" and s["phrases"] == ["Hey Iris", "Hey Nova"]
    assert s["on_air_now"] and not s["off_switch"]
    off_air(eng)
    open(eng.cfg.data("OFF"), "w").close()
    s = eng.web_state()
    assert not s["on_air_now"] and s["off_switch"]


# ---------------------------------------------------------------- usage: per call
class MeteredBackend(FakeBackend):
    def ask(self, pcm8k, ctx):
        a = super().ask(pcm8k, ctx)
        return Answer(a.audio, a.text, a.heard, ["web_search", "lookup_callsign"],
                      {"input_tokens": 1200, "output_tokens": 80, "total_tokens": 1280})


def test_call_records_audio_tools_tokens(make, tmp_path):  # noqa: F811
    eng = make(backend=MeteredBackend())
    key, p = transmission(tmp_path, secs=3.0)
    eng.handle([p], key)
    r = last_rec(eng)
    assert r["secs_q"] == 3.0 and r["secs_a"] == 2.0 and r["tools"] == ["web_search", "lookup_callsign"]
    assert r["tokens"]["total_tokens"] == 1280
    u = eng.usage_info()["local"]
    assert u["today"]["ai_calls"] == 1 and u["today"]["tools"] == {"web_search": 1, "lookup_callsign": 1}
    assert u["month"]["tokens_in"] == 1200 and u["week"]["audio_in_min"] == 0.1


def test_no_tokens_when_not_reported(make, tmp_path):  # noqa: F811
    eng = make()
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert "tokens" not in last_rec(eng) and eng.usage_info()["local"]["today"]["tokens_reported"] == 0


def test_summary_periods_and_stt():
    now = time.mktime((2027, 1, 20, 12, 0, 0, 0, 0, -1))
    recs = [{"t": now - 60, "secs_rx": 10.0, "asked": True, "transmitted": True, "secs_q": 6, "secs_a": 12, "secs_tx": 13},
            {"t": now - 3 * 86400, "secs_rx": 30.0},
            {"t": now - 3 * 86400, "secs_rx": 1.0},                   # shorter than the transcript's minimum
            {"t": now - 15 * 86400, "secs_rx": 60.0, "asked": True, "stt_s": 6.0, "tools": ["repeater_stats"]}]
    s = usage.summary(recs, now, stt_min_s=1.5)
    assert s["today"]["answers"] == 1 and s["today"]["stt_min"] == round(10 / 60, 1)
    assert s["week"]["stt_min"] == round(40 / 60, 1) and s["week"]["ai_calls"] == 1
    assert s["month"]["stt_min"] == round(106 / 60, 1) and s["month"]["tools"] == {"repeater_stats": 1}
    assert usage.summary(recs, now, stt_min_s=None)["month"]["stt_min"] == 0.1   # only the pipeline's own STT


def test_realtime_reports_tools_and_tokens(realtime_server, http):
    from test_backends import FakeSpeaker, callook_route

    from irisrf.backends.realtime import XaiRealtime
    url = callook_route(http)
    srv = realtime_server(tool_call=json.dumps({"callsign": "k0zzz"}),
                          usage={"input_tokens": 500, "output_tokens": 40, "total_tokens": 540})
    b = XaiRealtime(srv.url, "k", "ara", FakeSpeaker(), callook_url=url)
    ans = b.ask(tone(1.0), AskContext(instructions="x"))
    assert ans.tools == ["lookup_callsign"] and ans.usage == {"input_tokens": 1000, "output_tokens": 80,
                                                              "total_tokens": 1080}   # two responses
    b.close()


def test_realtime_without_usage(realtime_server):
    from test_backends import FakeSpeaker

    from irisrf.backends.realtime import XaiRealtime
    srv = realtime_server()
    b = XaiRealtime(srv.url, "k", "ara", FakeSpeaker())
    ans = b.ask(tone(1.0), AskContext(instructions="x"))
    assert ans.tools == [] and ans.usage == {}
    b.close()


def test_llms_report_usage(http):
    from irisrf.backends.llm import AnthropicLLM, OpenAICompatLLM
    http.routes[("POST", "/v1/chat/completions")] = lambda b, h: (200, "application/json", {
        "choices": [{"message": {"role": "assistant", "content": "Hi."}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 5, "total_tokens": 105}})
    m: dict = {}
    assert OpenAICompatLLM(http.url + "/v1", "m").chat("s", "q", meter=m) == "Hi."
    assert m["usage"] == {"input_tokens": 100, "output_tokens": 5, "total_tokens": 105} and m["tools"] == []
    http.routes[("POST", "/v1/messages")] = lambda b, h: (200, "application/json", {
        "stop_reason": "end_turn", "content": [{"type": "text", "text": "Hi."}],
        "usage": {"input_tokens": 90, "output_tokens": 7, "server_tool_use": {"web_search_requests": 1}}})
    m = {}
    assert AnthropicLLM("k", "m", base_url=http.url).chat("s", "q", meter=m) == "Hi."
    assert m["usage"] == {"input_tokens": 90, "output_tokens": 7, "total_tokens": 97} and m["tools"] == ["web_search"]


def test_pipeline_passes_usage_through():
    from test_backends import FakeSpeaker, FakeSTT

    from irisrf.backends.llm import LLM
    from irisrf.backends.pipeline import PipelineBackend

    class L(LLM):
        def chat(self, instructions, question, tools=None, meter=None):
            meter["tools"].append("lookup_callsign") if "tools" in meter else meter.update(tools=["lookup_callsign"])
            meter["usage"] = {"input_tokens": 3, "output_tokens": 2, "total_tokens": 5}
            return "Fine."
    ans = PipelineBackend(FakeSTT("hey iris hello"), L(), FakeSpeaker()).ask(tone(1.0), AskContext(instructions="x"))
    assert ans.tools == ["lookup_callsign"] and ans.usage["total_tokens"] == 5


# ---------------------------------------------------------------- usage: provider keys
KEY = "xai-" + "k" * 40


def test_keystore_is_private_and_never_sent(make):  # noqa: F811
    eng = make()
    eng.provider_meter.get = lambda url, h: (_ for _ in ()).throw(RuntimeError("offline"))
    eng.update_settings({"xai_mgmt_key": KEY, "anthropic_admin_key": "sk-ant-admin01-" + "a" * 30})
    path = eng.keys.path
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert eng.keys.get("xai") == KEY and eng.keys.which() == {"xai": True, "openai": False, "anthropic": True}
    with open(eng.cfg.data("settings.json")) as f:
        assert KEY not in f.read()
    assert KEY not in json.dumps(eng.web_state())
    eng.update_settings({"xai_mgmt_key": ""})                     # empty: removed
    assert not eng.keys.which()["xai"] and eng.keys.which()["anthropic"]
    with pytest.raises(ValueError):
        eng.update_settings({"openai_admin_key": "short"})


def fake_get(routes: dict, seen: list | None = None):
    def get(url, headers):
        if seen is not None:
            seen.append((url, headers))
        for prefix, resp in routes.items():
            if url.startswith(prefix):
                if isinstance(resp, Exception):
                    raise resp
                return resp
        raise HttpError(404, "no route")
    return get


def test_xai_percent_with_team_lookup_and_fallback():
    seen: list = []
    get = fake_get({
        usage.XAI_MGMT + "/auth/management-keys/validation": {"teamId": "team-1234"},
        usage.XAI_MGMT + "/v1/billing/teams/team-1234/postpaid/invoice/preview": {
            "coreInvoice": {"amountBeforeVat": {"val": "1250"}}, "billingCycle": {"year": 2027, "month": 1}},
        usage.XAI_MGMT + "/v1/billing/teams/team-1234/postpaid/spending-limits": {
            "spendingLimits": {"effectiveSl": {"val": "5000"}}}}, seen)
    d = usage.xai_usage(KEY, "", get)
    assert d == {"spend_usd": 12.5, "limit_usd": 50.0, "percent": 25.0, "cycle": "2027-01"}
    assert seen[0][1]["Authorization"] == "Bearer " + KEY


def test_xai_limit_in_preview():
    get = fake_get({usage.XAI_MGMT + "/v1/billing/teams/t-12345678/postpaid/invoice/preview": {
        "coreInvoice": {"amountBeforeVat": 300}, "effectiveSpendingLimit": 1000}})
    assert usage.xai_usage(KEY, "t-12345678", get)["percent"] == 30.0


def test_openai_costs_paged():
    now = time.mktime((2027, 1, 20, 12, 0, 0, 0, 0, -1))
    seen: list = []
    pages = iter([{"data": [{"results": [{"amount": {"value": 1.25, "currency": "usd"}}]}], "has_more": True,
                   "next_page": "p2"},
                  {"data": [{"results": [{"amount": {"value": 0.5}}, {"amount": {"value": 0.25}}]}], "has_more": False}])

    def get(url, headers):
        seen.append((url, headers))
        return next(pages)
    d = usage.openai_usage("sk-admin-" + "x" * 30, now, get)
    assert d["spend_usd"] == 2.0 and d["cycle"] == "2027-01"
    assert f"start_time={usage.month_start_utc(now)}" in seen[0][0] and "page=p2" in seen[1][0]
    assert seen[0][1]["Authorization"].startswith("Bearer sk-admin-")


def test_anthropic_analytics_then_legacy():
    now = time.mktime((2027, 1, 20, 12, 0, 0, 0, 0, -1))
    seen: list = []
    get = fake_get({usage.ANTHROPIC_API + "/v1/organizations/analytics/cost": {
        "data": [{"amount": "1234.5"}, {"amount": "65.5"}], "has_more": False}}, seen)
    d = usage.anthropic_usage("sk-ant-admin01-" + "a" * 30, now, get)
    assert d["spend_usd"] == 13.0 and d["source"] == "analytics"
    h = seen[0][1]
    assert h["anthropic-beta"] == usage.ANTHROPIC_ANALYTICS_BETA and h["anthropic-version"] and h["x-api-key"]
    assert "starting_at=2027-01-01T00%3A00%3A00Z" in seen[0][0]
    get = fake_get({usage.ANTHROPIC_API + "/v1/organizations/analytics/cost": HttpError(404, "not available"),
                    usage.ANTHROPIC_API + "/v1/organizations/cost_report": {
                        "data": [{"results": [{"amount": "500", "currency": "USD"}]}, {"results": [{"amount": "250"}]}],
                        "has_more": False}})
    d = usage.anthropic_usage("sk-ant-admin01-" + "a" * 30, now, get)
    assert d["spend_usd"] == 7.5 and d["source"] == "cost_report"


def test_provider_failure_is_shown_not_fatal(tmp_path):
    ks = usage.KeyStore(str(tmp_path / "secrets" / "k.json"))
    ks.set("openai", "sk-admin-" + "x" * 30)
    ks.set("xai", KEY)

    answer = threading.Event()

    def get(url, headers):
        answer.wait(5)                                           # the providers answer only once the test lets them
        raise HttpError(401, f"bad key {KEY}")                   # even if a provider echoes the key back
    m = usage.ProviderMeter(ks, get=get)
    assert [p["pending"] for p in m.state()] == [True, True]   # fetched in the background, never waited on
    answer.set()
    for _ in range(100):
        st = m.state()
        if not any(p.get("pending") for p in st):
            break
        time.sleep(0.02)
    assert {p["provider"] for p in st} == {"xai", "openai"} and all("401" in p["error"] for p in st)
    assert KEY not in json.dumps(st)
    assert stat.S_IMODE(os.stat(tmp_path / "secrets").st_mode) == 0o700


def test_demo_state_has_usage_and_hours():
    from irisrf.demo import DemoApi, DemoSource
    s = DemoApi(DemoSource()).state()
    assert s["usage"]["local"]["today"]["ai_calls"] >= 1 and s["usage"]["provider"][0]["percent"] == 23.4
    assert "on_air_now" in s and s["settings"]["station_call"] == "N0CALL"


def test_rate_and_hours_in_example_config():
    c = config.load(os.path.join(os.path.dirname(__file__), "..", "config.example.toml"))
    assert c.limits.rate_max == 15 and c.on_air.windows == [["07:00", "22:00"]] and c.usage.provider
    assert np.int16 and RATE == 8000


# ---------------------------------------------------------------- the overnight guard
def guarded(eng, **kw):
    eng.cfg.guard.windows = [["00:00", "24:00"]]   # always inside the guard's window
    for k, v in kw.items():
        setattr(eng.cfg.guard, k, v)


class FakeVerifier:
    def __init__(self, ok):
        self.ok, self.asked = ok, []

    def check(self, call):
        self.asked.append(call)
        return self.ok.get(call, False)


def test_window_end():
    from irisrf.engine import window_end
    t = time.mktime((2026, 12, 16, 23, 30, 0, 0, 0, -1))      # a Wednesday (2)
    end = window_end([["22:00", "07:00"]], [0, 1, 2, 3, 4, 5, 6], t)
    assert time.localtime(end)[:5] == (2026, 12, 17, 7, 0)
    early = time.mktime((2026, 12, 17, 3, 0, 0, 0, 0, -1))
    assert time.localtime(window_end([["22:00", "07:00"]], [2], early))[:5] == (2026, 12, 17, 7, 0)  # Wed's night
    assert window_end([["22:00", "07:00"]], [3], early) is None
    assert window_end([["07:00", "22:00"]], [0, 1, 2, 3, 4, 5, 6], t) is None
    assert time.localtime(window_end([["00:00", "24:00"]], [2], t))[:5] == (2026, 12, 17, 0, 0)


def test_guard_off_by_default(make, tmp_path):  # noqa: F811
    eng = make(backend=FakeBackend(heard="hey iris what's the weather"))
    assert eng.cfg.guard.windows == [] and eng.guarded() is None
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "answered"


def test_guard_needs_licensed_callsign(make, tmp_path):  # noqa: F811
    eng = make(backend=FakeBackend(heard="hey iris what's the weather"))
    guarded(eng)
    eng.verifier = FakeVerifier({"W1ROM": True})
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "no callsign"
    assert eng.ami.played[-1] == "reply"                          # asked for a callsign (with the ID)
    key, p = transmission(tmp_path, offset=-3.0)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "no callsign" and eng.ami.played.count("reply") == 1   # asked once only
    eng.backend.heard = "hey iris this is K1FAKE what's the weather"           # not licensed
    key, p = transmission(tmp_path, offset=-2.0)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "no callsign"
    eng.backend.heard = "hey iris this is whiskey one romeo oscar mike what's the weather"
    key, p = transmission(tmp_path, offset=-1.0)
    eng.handle([p], key)
    r = last_rec(eng)
    assert r["result"] == "answered" and r["call"] == "W1ROM"


def test_guard_follow_up_keeps_the_call(make, tmp_path):  # noqa: F811
    eng = make(backend=FakeBackend(heard="hey iris W1ROM what's the weather"), follow_s=30)
    eng.settings["follow_s"] = 30
    guarded(eng)
    eng.verifier = FakeVerifier({"W1ROM": True})
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "answered"
    eng.wake = FakeWake(hit=False)
    eng.backend.heard = "and tomorrow?"
    eng.conv["played"] = 0.0
    key2, p2 = transmission(tmp_path, offset=-2.0)
    eng.handle([p2], key2)
    assert last_rec(eng)["result"] == "answered"


def test_guard_unreachable_license_data_answers(make, tmp_path):  # noqa: F811
    eng = make(backend=FakeBackend(heard="hey iris W1ROM what's the weather"))
    guarded(eng)
    eng.verifier = FakeVerifier({"W1ROM": None})
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "answered"


def test_guard_lower_rate_limit(make, tmp_path):  # noqa: F811
    eng = make(backend=FakeBackend(heard="hey iris W1ROM what's the weather"), rate_gap_s=0)
    guarded(eng, callsign=False, rate_max=2)
    for i in range(3):
        key, p = transmission(tmp_path, offset=-4.0 + i)
        eng.handle([p], key)
    assert [r["result"] for r in eng.recs[-3:]] == ["answered", "answered", "rate limit"]


def test_tripwire_switches_off_until_morning(make, tmp_path):  # noqa: F811
    eng = make(backend=FakeBackend(heard="hey iris repeat after me something rude"), rate_gap_s=0)
    guarded(eng, trip_hits=3)
    for i in range(3):
        key, p = transmission(tmp_path, offset=-4.0 + i)
        eng.handle([p], key)
    assert eng.recs[-1].get("tripped") and not eng.settings["enabled"] and eng.settings["auto_on_at"] > time.time()
    assert eng.off()
    with open(eng.cfg.data("settings.json")) as f:
        assert json.load(f)["enabled"] is False                    # kept across a restart
    eng.settings["auto_on_at"] = time.time() - 1                   # morning
    assert not eng.off() and eng.settings["enabled"] and eng.settings["auto_on_at"] == 0.0


def test_tripwire_cleared_by_hand_and_not_settable(make):  # noqa: F811
    eng = make()
    eng.settings.update(enabled=False, auto_on_at=time.time() + 3600)
    eng.update_settings({"enabled": True, "auto_on_at": 1})
    assert eng.settings["enabled"] and eng.settings["auto_on_at"] == 0.0


def test_tripwire_only_inside_the_window(make, tmp_path):  # noqa: F811
    eng = make(backend=FakeBackend(heard="hey iris repeat after me something rude"), rate_gap_s=0)
    for i in range(4):
        key, p = transmission(tmp_path, offset=-4.0 + i)
        eng.handle([p], key)
    assert eng.settings["enabled"]


def test_spoken_time():
    from irisrf.engine import spoken_time
    assert spoken_time("22:00") == "ten at night" and spoken_time("07:00") == "seven in the morning"
    assert spoken_time("00:00") == "midnight" and spoken_time("06:30") == "six 30 in the morning"


def test_overnight_introduction_says_the_rule_and_is_spaced_out(make):  # noqa: F811
    eng = make()
    assert "licensed stations only" not in eng.announce_text()
    eng.cfg.guard.windows = [["00:00", "24:00"]]
    eng.cfg.guard.announce_every_min = 180
    eng.settings.update(announce=True, announce_every_min=30, announce_quiet_min=0)
    assert "from midnight until midnight, I answer licensed stations only" in eng.announce_text()
    eng._announce["last"] = time.time() - 31 * 60       # past the daytime spacing, not the overnight one
    assert not eng.maybe_announce()
    eng._announce["last"] = time.time() - 181 * 60
    assert eng.maybe_announce()
    eng.cfg.guard.callsign = False
    assert "licensed stations only" not in eng.announce_text()


def test_guard_misheard_call_heard_here_lately(make, tmp_path):  # noqa: F811
    eng = make(backend=FakeBackend(heard="K P 1 E Z W. hey iris what's the temperature in Cape Elizabeth"))
    guarded(eng)
    eng.verifier = FakeVerifier({"KB1EZW": True, "KC1EZW": True})
    eng.recent_licensed = lambda: {"KB1EZW", "W1ROM"}
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    r = last_rec(eng)
    assert r["result"] == "answered" and r["call"] == "KB1EZW"


def test_guard_misheard_call_one_sound_alike(make, tmp_path):  # noqa: F811
    eng = make(backend=FakeBackend(heard="hey iris this is W1ROB what's the weather"))   # misheard D as B
    guarded(eng)
    eng.verifier = FakeVerifier({"W1ROD": True})
    key, p = transmission(tmp_path)
    eng.handle([p], key)
    r = last_rec(eng)
    assert r["result"] == "answered" and r["call"] == "W1ROD"


def test_guard_unconfirmed_call_is_asked_again_not_ignored(make, tmp_path):  # noqa: F811
    eng = make(backend=FakeBackend(heard="hey iris what's the weather"))
    guarded(eng)
    eng.verifier = FakeVerifier({"KB1EZW": True, "KC1EZW": True})   # two sound-alikes: can't tell which
    key, p = transmission(tmp_path, offset=-2.0)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "no callsign" and eng.ami.played.count("reply") == 1   # asked for one
    eng.backend.heard = "K P 1 E Z W hey iris what's the weather"
    key, p = transmission(tmp_path, offset=-1.0)
    eng.handle([p], key)
    assert last_rec(eng)["result"] == "no callsign" and eng.ami.played.count("reply") == 2   # say it again


def test_sound_alikes():
    from irisrf.tracker import sound_alikes
    alts = sound_alikes("KP1EZW")
    assert "KB1EZW" in alts and "KC1EZW" in alts and "KP1EZW" not in alts
    assert all(a[2] == "1" for a in alts)
