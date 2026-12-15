"""Plugins (irisrf/plugins) and the AllStar status plugin."""

from __future__ import annotations

import pytest
from test_engine import FakeAmi, make  # noqa: F401  (fixture)

from irisrf import config, functions, plugins
from irisrf.plugins.allstar import AllStarPlugin, parse_lstats, parse_nodes

LSTATS = """Response: Success
Message: Command output follows
Output: NODE      PEER                RECONNECTS  DIRECTION  CONNECT TIME        CONNECT STATE
Output: ----      ----                ----------  ---------  ------------        -------------
Output: 2560      192.0.2.10          0           OUT        00:12:31            ESTABLISHED
Output: 27225     198.51.100.4        1           IN         01:02:03            ESTABLISHED

Response: Goodbye
"""
NODES = """Response: Success
Output: ************************* CONNECTED NODES *************************
Output:
Output: T2560, R27225, T41111, T41112
Output:
"""
NONE_L = "Output: NODE      PEER                RECONNECTS  DIRECTION  CONNECT TIME        CONNECT STATE\nOutput: ----\n"
NONE_N = "Output: ************************* CONNECTED NODES *************************\nOutput: \nOutput: <NONE>\n"


class NodeAmi(FakeAmi):
    def __init__(self, lstats=LSTATS, nodes=NODES):
        super().__init__()
        self.lstats, self.nodes, self.commands = lstats, nodes, []

    def command(self, cmd):
        self.commands.append(cmd)
        return self.lstats if cmd.startswith("rpt lstats") else self.nodes


class Engine:
    def __init__(self, ami):
        self.cfg, self.ami = config.Config(), ami


def test_parses_real_node_output():
    assert parse_lstats(LSTATS) == [
        {"node": "2560", "direction": "OUT", "connected_for": "00:12:31", "state": "established"},
        {"node": "27225", "direction": "IN", "connected_for": "01:02:03", "state": "established"}]
    assert parse_nodes(NODES) == {"2560": "transceive", "27225": "monitor (listen only)", "41111": "transceive",
                                  "41112": "transceive"}
    assert parse_lstats(NONE_L) == [] and parse_nodes(NONE_N) == {}


def test_status_tool_says_what_we_are_linked_to():
    ami = NodeAmi()
    p = AllStarPlugin(Engine(ami), {"names": {"2560": "the Maine hub"}})
    r = functions.call(p.tools()[0], "{}")
    assert r["node"] == "1999" and r["linked"] and r["also_reachable_through_them"] == 2
    assert r["links"][0] == {"node": "2560", "direction": "OUT", "connected_for": "00:12:31", "state": "established",
                             "mode": "transceive", "name": "the Maine hub"}
    assert r["links"][1]["mode"] == "monitor (listen only)"
    assert ami.commands == ["rpt lstats 1999", "rpt nodes 1999"]
    idle = functions.call(AllStarPlugin(Engine(NodeAmi(NONE_L, NONE_N)), {}).tools()[0], {})
    assert idle["linked"] is False and idle["links"] == []


def test_it_is_read_only():
    p = AllStarPlugin(Engine(NodeAmi()), {})
    with pytest.raises(PermissionError):
        p._run("rpt cmd 1999 ilink 3 2560")
    with pytest.raises(ValueError):
        AllStarPlugin(Engine(NodeAmi()), {"node": "1999; rpt cmd"})
    with pytest.raises(ValueError):
        AllStarPlugin(Engine(NodeAmi()), {"connect": True})
    err = functions.call(AllStarPlugin(Engine(type("A", (), {"command": lambda s, c: 1 / 0})()), {}).tools()[0], {})
    assert "error" in err                                    # a node error comes back as a result, never raised


def test_loading_is_per_station_and_never_fatal():
    logged = []
    eng = Engine(NodeAmi())
    got = plugins.load(eng, {"allstar": {"enabled": True}, "off": {"enabled": False}, "nope": {"enabled": True},
                             "broken": {"enabled": True}}, lambda *a: logged.append(" ".join(map(str, a))))
    assert [p.name for p in got] == ["allstar"]
    assert any("nope: not installed" in m for m in logged)
    assert plugins.load(eng, {}, print) == []
    logged.clear()
    assert plugins.load(eng, {"allstar": {"enabled": True, "bogus": 1}}, lambda *a: logged.append(str(a))) == []
    assert "failed to load" in logged[0]


def test_config_and_engine_wire_it_in(tmp_path, make):  # noqa: F811
    p = tmp_path / "c.toml"
    p.write_text('[plugins.allstar]\nenabled = true\nnames = { "2560" = "the hub" }\n')
    assert config.load(str(p)).plugins == {"allstar": {"enabled": True, "names": {"2560": "the hub"}}}
    p.write_text('[plugins]\nallstar = true\n')
    with pytest.raises(ValueError):
        config.load(str(p))
    eng = make(plugins={"allstar": {"enabled": True}})
    assert any(t.name == "node_status" for t in eng.backend.extra_tools)
    assert "node_status" in eng.instructions() and "can't connect" in eng.instructions()
    assert "node_status" not in make().instructions()
