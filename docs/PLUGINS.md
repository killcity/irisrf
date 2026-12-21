# Plugins

Plugins give the assistant extra abilities. Each one is off until a station turns it on in its config:

```toml
[plugins.allstar]
enabled = true
```

A plugin that fails to load is logged and skipped: it never stops the assistant.

## Built in

### `allstar`: node status (read only)

"Hey Iris, what are we connected to?" The assistant answers from the node itself: which nodes it's linked to,
in which mode (transceive or monitor), which direction and for how long, and how many more nodes are reachable
through them.

It uses the manager interface IrisRF already has for playing audio and runs only `rpt lstats <node>` and
`rpt nodes <node>`: anything else is refused in code. It can't connect or disconnect nodes.

```toml
[plugins.allstar]
enabled = true
node = "1999"                              # default: [node] number
names = { "2560" = "the Maine hub" }       # optional: how to say some nodes
```

### `kraken`: direction finding (KrakenSDR)

```toml
[plugins.kraken]
enabled = true
```

Then, on the web page's Plugins tab, list the receivers (`name, http://host:8081, latitude, longitude`; the
position may be left out when the receiver has GPS) and switch direction finding on. Each receiver runs the
krakensdr_doa software tuned to the repeater's **input** frequency; the plugin reads its `DOA_value.html` output
about once a second. Every key-up jammer watch flags gets each receiver's bearing over that key-up (readings below
confidence 2 are ignored), and two or more receivers give an estimated crossing point. Bearings are kept in the
jammer log and its CSV. The `jammer_bearings` tool reports only those measurements.

## Writing one

A plugin is a class derived from `irisrf.plugins.Plugin` in its own Python package, registered under the
`irisrf.plugins` entry-point group:

```toml
# your plugin's pyproject.toml
[project.entry-points."irisrf.plugins"]
my_plugin = "my_package.plugin:MyPlugin"
```

```python
from irisrf.functions import Tool
from irisrf.plugins import Plugin


class MyPlugin(Plugin):
    name = "my_plugin"
    description = "What it does, in one line."

    def tools(self):
        return [Tool("my_tool", "When the assistant should use it.",
                     {"type": "object", "properties": {}}, lambda args: {"answer": 42})]

    def instructions(self):
        return "- One or two lines telling the assistant about my_tool."
```

`self.engine` is the running engine (`.cfg`, `.ami`, `.log`) and `self.options` the plugin's config section
without `enabled`. A tool returns a JSON-able result; an exception comes back to the assistant as an error, never
raised. Everything the assistant says still goes through IrisRF's on-air filters (see PART97.md): a plugin can't
put anything on the air directly.

Plugins in separate packages are your own work under your own license; IrisRF's Apache-2.0 doesn't require them to
use it.
