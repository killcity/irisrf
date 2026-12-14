"""Command line: ``irisrf run``, ``irisrf demo``, and test helpers (``wake``, ``ask``, ``sounds``)."""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__


def _cfg(path: str | None):
    from .config import load
    path = path or os.environ.get("IRISRF_CONFIG") or ("config.toml" if os.path.exists("config.toml") else None)
    if path is None:
        sys.exit("no config file: pass -c config.toml or set IRISRF_CONFIG (see config.example.toml)")
    return load(path)


def cmd_run(a) -> None:
    from . import web
    from .engine import Engine
    cfg = _cfg(a.config)
    eng = Engine(cfg)
    if cfg.web.enabled:
        web.start(web.EngineApi(eng), cfg.web.bind, cfg.web.port, cfg.web.user)
        eng.log("web page on port", cfg.web.port)
    eng.run()


def cmd_demo(a) -> None:
    from .demo import serve
    serve(a.port, a.bind)


def cmd_wake(a) -> None:
    """Where the wake phrase is in a WAV file (no network)."""
    from .audio import read_wav
    from .wake import WakeDetector, ensure_feature_models
    cfg = _cfg(a.config)
    w = cfg.wake
    mel, emb = (w.melspec_model, w.embedding_model) if w.melspec_model else ensure_feature_models(cfg.data("models"))
    # --model checks one model; otherwise every configured wake model, each with its own threshold (as the engine)
    det = WakeDetector(a.model or w.all_models(), a.threshold if a.threshold is not None else w.threshold, w.window_s,
                       w.ncpu, mel, emb, thresholds=None if a.model else w.thresholds)
    x, sr = read_wav(a.wav)
    t, score = det.find(x, sr)
    print(f"wake phrase {f'ends at {t:.2f}s' if t is not None else 'not found'}; best score {score:.3f}")


def cmd_ask(a) -> None:
    """Ask the configured backend about a WAV file and save the answer: no radio, no wake check."""
    from . import prompt
    from .audio import RATE, read_wav, resample, write_wav
    from .backends import AskContext, make_backend
    from .safety import called_regex
    cfg = _cfg(a.config)
    backend = make_backend(cfg, print)
    web = cfg.assistant.web_search and backend.supports_web_search
    st = cfg.station
    base = prompt.base_instructions(cfg, web) + prompt.station_line(st.callsign, st.licensee, st.operator_name)
    if hasattr(backend, "base_instructions"):
        backend.base_instructions = base
    called = called_regex(cfg.assistant.aliases)
    x, sr = read_wav(a.wav)
    ans = backend.ask(resample(x, sr, RATE), AskContext(instructions=base, followup=a.no_name_check,
                                                        called=lambda s: bool(called.search(s or "")), log=print))
    write_wav(a.out, ans.audio)
    print(f"heard: {ans.heard}\nanswer: {ans.text}\nseconds: {len(ans.audio) / RATE:.1f} -> {a.out}")
    if ans.tools or ans.usage:
        print(f"tools: {', '.join(ans.tools) or 'none'}  tokens: {ans.usage or 'not reported'}")


def cmd_sounds(a) -> None:
    from . import sounds
    from .audio import write_wav
    os.makedirs(a.dir, exist_ok=True)
    for sid in sounds.ids():
        write_wav(os.path.join(a.dir, f"ack_{sid}.wav"), sounds.make(sid))
    print("wrote", len(sounds.ids()), "sounds to", a.dir)


def cmd_totp(a) -> None:
    """A new authenticator secret for the web sign-in, written to a file only you can read."""
    import os

    from .web.auth import new_totp_secret, totp_uri
    secret = new_totp_secret()
    if a.out:
        fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)   # never overwrites an existing secret
        with os.fdopen(fd, "w") as f:
            f.write(secret + "\n")
        print(f"secret written to {a.out} (set [web] totp_file to it)")
    print("add this to your authenticator app (scan it as a QR code, or type the secret):")
    print(" ", totp_uri(secret, a.account))
    print("  secret:", " ".join(secret[i:i + 4] for i in range(0, len(secret), 4)))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="irisrf", description="IrisRF: a voice assistant for an AllStarLink node")
    p.add_argument("--version", action="version", version=f"irisrf {__version__}")
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="run the assistant (default)")
    r.add_argument("-c", "--config")
    d = sub.add_parser("demo", help="web page only, with made-up sample data (no radio, no keys, no network)")
    d.add_argument("--port", type=int, default=8090)
    d.add_argument("--bind", default="127.0.0.1")
    w = sub.add_parser("wake", help="check a WAV file for the wake phrase")
    w.add_argument("wav")
    w.add_argument("-c", "--config")
    w.add_argument("--model")
    w.add_argument("--threshold", type=float)
    k = sub.add_parser("ask", help="ask the backend about a WAV file, save the answer")
    k.add_argument("wav")
    k.add_argument("out", nargs="?", default="answer.wav")
    k.add_argument("-c", "--config")
    k.add_argument("--no-name-check", action="store_true", help="answer even if the name isn't heard")
    s = sub.add_parser("sounds", help="write the chirp sounds as WAV files")
    s.add_argument("dir", nargs="?", default="sounds")
    t = sub.add_parser("totp", help="make an authenticator (TOTP) secret for the web sign-in")
    t.add_argument("out", nargs="?", help="file to write it to (must not exist yet)")
    t.add_argument("--account", default="admin", help="the name shown in the authenticator app")
    a = p.parse_args(argv)
    if a.cmd is None:
        a = p.parse_args(["run", *(argv if argv is not None else sys.argv[1:])])
    {"run": cmd_run, "demo": cmd_demo, "wake": cmd_wake, "ask": cmd_ask, "sounds": cmd_sounds, "totp": cmd_totp}[a.cmd](a)


if __name__ == "__main__":
    main()
