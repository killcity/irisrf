# Backends

A backend turns the question (the whole transmission, as audio) into an answer (audio and text) and reports what it
heard. IrisRF checks the transcript for the assistant's name before anything is transmitted, so every backend must
produce a transcript. Choose one with `[backend] type`; keys come from environment variables or files
(`key_env` / `key_file`), never from the config file itself.

| type | speed (cloud, measured on a Pi 4) | web search | callsign lookup | notes |
|---|---|---|---|---|
| `xai_realtime` | ~2.5 s to the answer | yes (built in) | yes | 8 kHz in and out, no resampling |
| `openai_realtime` | similar (not measured on air yet) | no | yes | 24 kHz, resampled |
| `pipeline` | depends on the parts | Anthropic only | if the LLM supports tools | can be fully local |
| `gemini_live` | | | | not implemented yet |

The fixed clips (the voice ID, "Checking on that.", the rate-limit notice) are made once with the backend's
text-to-speech in the current voice and kept in the play directory.

The callsign tracker and transcript rescue (`[tracker]`) transcribe every transmission in the background. With
`stt = "backend"` they use the backend's provider (xAI or OpenAI speech-to-text for the realtime backends, the
pipeline's own STT). Set `stt = "none"` to save cost (you lose the rescue and the callsign statistics).

## xAI (Grok voice agent)

```toml
[backend]
type = "xai_realtime"
voice = "ara"                    # the web page lists the voices xAI offers

[backend.xai]
key_env = "XAI_API_KEY"          # or key_file = "/run/secrets/xai_key"
model = "grok-voice-latest"
warm = false                     # true: keep a connection open between questions (~1 s faster; idle
                                 # connected time may be billed)
```

If you use "Grok" as the assistant's name and wake phrase, set the aliases to the spellings STT produces:

```toml
[assistant]
name = "Grok"
aliases = ["grok", "grokk", "grock", "groq", "grog", "groc", "grawk"]
[wake]
phrase = "Hey Grok"
model = "/config/hey_grok.onnx"  # your own model
```

## OpenAI Realtime

```toml
[backend]
type = "openai_realtime"
voice = "marin"

[backend.openai]
key_env = "OPENAI_API_KEY"
model = "gpt-realtime"
transcription_model = "gpt-4o-mini-transcribe"   # the input transcript (the name check needs it)
tts_model = "gpt-4o-mini-tts"                    # for the fixed clips
```

OpenAI's Realtime API has no built-in web search: the instructions tell the assistant it has no live information.

## Pipeline: speech-to-text, language model, text-to-speech

Each part is configured on its own. Mix cloud and local freely.

### Speech to text (`[backend.stt]`)

```toml
provider = "faster_whisper"   # local (pip install "irisrf[whisper]"); model downloads on first use
model = "base.en"             # tiny.en / base.en on a Pi 5; small.en+ on a PC
device = "auto"               # "cuda" on an NVIDIA GPU
compute_type = "int8"
```
```toml
provider = "openai"           # OpenAI, or any OpenAI-compatible transcription server on your LAN
base_url = "https://api.openai.com/v1"
model = "gpt-4o-mini-transcribe"
key_env = "OPENAI_API_KEY"
```
```toml
provider = "xai"
key_env = "XAI_API_KEY"
```

### Language model (`[backend.llm]`)

Any **OpenAI-compatible chat-completions** endpoint:

```toml
provider = "openai_compat"
base_url = "https://api.openai.com/v1"        # OpenAI
# base_url = "https://openrouter.ai/api/v1"   # OpenRouter
# base_url = "http://192.0.2.10:11434/v1"     # Ollama
# base_url = "http://192.0.2.10:1234/v1"      # LM Studio
# base_url = "http://192.0.2.10:8080/v1"      # llama.cpp server
# base_url = "http://192.0.2.10:8000/v1"      # vLLM
model = "gpt-4.1-mini"
key_env = "LLM_API_KEY"       # leave unset for a local server without a key
tools = true                  # false if the model/server doesn't support tool calling
# extra_body = { temperature = 0.4 }          # passed through as-is
```

**Anthropic** (Messages API, tool use, optional server-side web search):

```toml
provider = "anthropic"
model = "claude-opus-5-5"     # any current Claude model; a smaller one answers faster
key_env = "ANTHROPIC_API_KEY"
max_tokens = 1024
web_search = true             # uses Anthropic's web search tool if [assistant] web_search is on
extra_body = { output_config = { effort = "low" } }   # less thinking, faster answers for short radio replies
```

### Text to speech (`[backend.tts]`)

```toml
provider = "piper"            # local; Piper is a separate program (GPL-3.0): pip install piper-tts
command = "piper"
voices = { amy = "/config/piper/en_US-amy-medium.onnx", ryan = "/config/piper/en_US-ryan-medium.onnx" }
```
```toml
provider = "openai"           # OpenAI, or an OpenAI-compatible speech server (e.g. a local Kokoro server)
model = "gpt-4o-mini-tts"
key_env = "OPENAI_API_KEY"
# voices = ["alloy", "marin"] # the list shown on the web page
```
```toml
provider = "xai"
key_env = "XAI_API_KEY"
```

Piper voices have different licenses (see each voice's `MODEL_CARD`); check before you put one on the air.

## A fully local station

```toml
[backend]
type = "pipeline"
voice = "amy"
[backend.stt]
provider = "faster_whisper"
model = "small.en"
[backend.llm]
provider = "openai_compat"
base_url = "http://192.0.2.10:11434/v1"
model = "llama3.1:8b"
[backend.tts]
provider = "piper"
voices = { amy = "/config/piper/en_US-amy-medium.onnx" }
[tracker]
stt = "backend"
[assistant]
web_search = false
```

The Docker image does not include faster-whisper or Piper. Build with
`--build-arg EXTRAS=wake,realtime,whisper` for faster-whisper, and install Piper yourself (or run it in its own
container and use an OpenAI-compatible speech server instead).

## Writing a backend

Subclass `irisrf.backends.base.Backend` and implement `ask(pcm8k, ctx) -> Answer` and `speak(text)`. Call
`ctx.on_heard()` once the name is heard (the chirp), `ctx.on_slow()` if the answer takes longer than `ctx.slow_s`,
and return the transcript in `Answer.heard`. Register it in `irisrf/backends/__init__.py` and add tests with a
mock server in `tests/`.
