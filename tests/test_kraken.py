"""KrakenSDR direction finding (plugins/kraken.py)."""
import pytest

from irisrf.plugins.kraken import Kraken, check_stations, circ_mean, fix, parse

LINE = "1766275200000, 212, 14.5, -40.2, 447750000, UCA, 120, hill, 43.70, -70.33, 0, 0, GPS, R, R, R, R, " + \
       ", ".join("0.1" for _ in range(360))


def test_parse_and_mean():
    r = parse(LINE + "\n" + LINE.replace(" 212,", " 100,", 1).replace("14.5", "3.0", 1) + "\nnot,a,line\n")
    assert len(r) == 2 and r[0]["bearing"] == 212 and r[0]["conf"] == 14.5 and r[0]["lat"] == 43.70
    assert r[0]["hz"] == 447750000 and r[0]["id"] == "hill"
    b, agree = circ_mean([350, 10])
    assert round(b) in (0, 360) and agree > 0.9


def test_fix_crosses_two_lines():
    # station A at (43.70, -70.40) looking east, B at (43.60, -70.30) looking north: crossing near (43.70, -70.30)
    f = fix([{"lat": 43.70, "lon": -70.40, "bearing": 90}, {"lat": 43.60, "lon": -70.30, "bearing": 0}])
    assert abs(f["lat"] - 43.70) < 0.01 and abs(f["lon"] + 70.30) < 0.01
    assert fix([{"lat": 43.7, "lon": -70.4, "bearing": 90}]) is None
    assert fix([{"lat": 43.70, "lon": -70.40, "bearing": 270}, {"lat": 43.60, "lon": -70.30, "bearing": 180}]) is None


def test_check_stations():
    s = check_stations([{"name": "Hill<b>", "url": "http://192.168.1.50:8081/", "lat": "43.7", "lon": "-70.3"},
                        {"name": "", "url": "https://kraken.example.org"}])
    assert s[0] == {"name": "Hillb", "url": "http://192.168.1.50:8081", "lat": 43.7, "lon": -70.3}
    assert s[1]["name"] == "Station 2" and "lat" not in s[1]
    for bad in ("file:///etc/passwd", "http://x/y?z", "ftp://h", ""):
        with pytest.raises(ValueError):
            check_stations([{"url": bad}])


def test_take_over_a_key_up():
    settings = {"kraken": True, "kraken_stations": [
        {"name": "A", "url": "http://a", "lat": 43.70, "lon": -70.40},
        {"name": "B", "url": "http://b", "lat": 43.60, "lon": -70.30}]}
    brg = {"http://a": 90, "http://b": 0}
    k = Kraken(settings, fetch=lambda u: LINE.replace(" 212,", f" {brg[u]},", 1))
    for t in (100.0, 101.0, 102.0):
        k.poll_once(now=t)
    got = k.take(100.0, 102.0)
    assert [d["bearing"] for d in got["df"]] == [90, 0] and got["df"][0]["n"] == 3
    assert abs(got["fix"]["lat"] - 43.70) < 0.01
    assert k.take(500.0, 501.0) is None                   # nothing heard then
    settings["kraken"] = False
    assert k.take(100.0, 102.0) is None


def test_unreachable_station_is_reported(tmp_path):
    def boom(u):
        raise OSError("down")
    k = Kraken({"kraken": True, "kraken_stations": [{"name": "A", "url": "http://a"}]}, fetch=boom)
    k.poll_once(now=1.0)
    assert k.state()["stations"][0]["ok"] is False


def test_plugin_loads_before_engine_settings():
    from irisrf.plugins.kraken import KrakenPlugin

    class Eng:
        log = staticmethod(lambda *a: None)
    e = Eng()
    p = KrakenPlugin(e, {})
    assert p.kraken.on() is False and p.info()["kraken"]["stations"] == []
    e.settings = {"kraken": True, "kraken_stations": [{"name": "A", "url": "http://a"}]}
    assert p.kraken.on() is True
    p.kraken.stop()
