"""r4u: the one command shells, hotkeys and apps call."""
import json
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

from . import sources
from .daemon import state_file

USAGE = """usage:
  r4u "text"            read text            cmd | r4u     read piped text
  r4u FILE [--pages 3-10]                    read a .pdf, .txt or .md file
  r4u sel               read the highlighted text, or stop if already reading (hotkey)
  r4u clip              same for the clipboard
  r4u stop | pause | resume | status | quit
  r4u synth --info      sample rate of raw output (for apps like Tympanicz)
  r4u synth --raw       sentences on stdin, one per line -> 16-bit mono PCM on stdout
                        add --studio for the audiobook voice, or --voice LABEL; --lang de for German
  r4u bench FILE|TEXT [--voices a,b] [--out DIR]
                        voices: labels from config.toml, or "kokoro:bf_emma", "voxcpm:a calm narrator"
                        (use ; between voices when a description contains commas)
                        read the same passage with every voice in your config, save WAVs to compare"""


def request(cmd: str, **kw) -> dict:
    for attempt in range(50):
        try:
            st = json.loads(state_file().read_text())
            with socket.create_connection(("127.0.0.1", st["port"]), timeout=5) as s:
                s.sendall(json.dumps({"cmd": cmd, "token": st["token"], **kw}).encode() + b"\n")
                return json.loads(s.makefile().readline())
        except (OSError, ValueError, KeyError):
            if cmd in ("status", "stop", "quit"):
                return {"ok": True, "speaking": False, "current": "", "down": True}
            if attempt == 0:
                _start_daemon()
            time.sleep(0.1)
    raise SystemExit("r4u: the read4u daemon did not start (try: python -m read4u.daemon)")


def _start_daemon():
    state_file().unlink(missing_ok=True)  # a stale file from a crashed daemon
    flags = {"creationflags": 0x00000008 | 0x00000200} if sys.platform == "win32" else {"start_new_session": True}
    subprocess.Popen([sys.executable, "-m", "read4u.daemon"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, **flags)  # DETACHED_PROCESS | NEW_PROCESS_GROUP


def toggle(text_fn) -> dict:
    if request("status").get("speaking"):
        return request("stop")
    return request("say", text=text_fn())


def _opt(args: list[str], flag: str, default=None):
    return args[args.index(flag) + 1] if flag in args else default


def _engine(label: str, lang: str = "en"):
    from . import config, engines
    v = config.voice(label, lang=lang)
    return engines.load(v.pop("engine"), **v)


def synth(args: list[str]):
    from .textprep import sentences
    # explicit, not detected: --info must report the rate --raw will use, and lines are spoken as they arrive
    lang = _opt(args, "--lang", "en")
    engine = _engine(_opt(args, "--voice") or ("studio" if "--studio" in args else "live"), lang)
    if "--info" in args:
        print(engine.rate)
        return
    import numpy as np
    out = sys.stdout.buffer
    for line in sys.stdin:
        for s in sentences(line, lang):
            pcm = np.clip(engine.synth(s), -1, 1)
            out.write((pcm * 32767).astype("<i2").tobytes())
            out.flush()


def bench(args: list[str]):
    """Same passage, every voice: WAVs plus how long each took (RTF < 1 = faster than real time)."""
    import wave
    import numpy as np
    from . import config
    from .textprep import language, sentences
    src = " ".join(a for a in args if not a.startswith("--") and a not in
                   (_opt(args, "--voices"), _opt(args, "--out"), _opt(args, "--lang")))
    text = sources.read_file(src) if Path(src).is_file() else src or (
        "The old lighthouse keeper climbed the stairs one last time. Below him, the sea was calm, "
        "silver under the moon. \"Forty years,\" he said quietly, \"and it never once let me down.\"")
    lang = _opt(args, "--lang") or language(text)
    passage, n = [], 0
    for s in sentences(text, lang):  # about one minute of reading
        if n > 900:
            break
        passage.append(s)
        n += len(s)
    labels = (_opt(args, "--voices") or ",".join(config.load()["voices"])).split(";" if ";" in (_opt(args, "--voices") or "") else ",")
    out = Path(_opt(args, "--out", "read4u-bench")).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    for label in labels:
        try:
            t0 = time.time()
            engine = _engine(label, lang)
            t1 = time.time()
            audio = np.concatenate([engine.synth(s) for s in passage])
            t2 = time.time()
        except (Exception, SystemExit) as e:
            print(f"{label:16} failed: {e}")
            continue
        name = re.sub(r"[^\w.-]+", "_", label)[:60]
        with wave.open(str(out / f"{name}.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(engine.rate)
            w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
        secs = len(audio) / engine.rate
        print(f"{label:16} load {t1 - t0:5.1f}s  {secs:5.1f}s audio in {t2 - t1:5.1f}s  "
              f"RTF {(t2 - t1) / max(secs, 1e-9):.2f}  -> {out / (name + '.wav')}")


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    pages = None
    if "--pages" in args:
        i = args.index("--pages")
        pages = args[i + 1]
        del args[i:i + 2]
    cmd = args[0] if args else None

    if cmd in ("-h", "--help", "help") or (cmd is None and sys.stdin.isatty()):
        print(USAGE)
        return
    if cmd == "synth":
        return synth(args[1:])
    if cmd == "bench":
        return bench(args[1:])
    if cmd in ("stop", "pause", "resume", "quit"):
        reply = request(cmd)
    elif cmd == "status":
        reply = request("status")
        print(("speaking: " + reply["current"]) if reply.get("speaking") else "idle")
    elif cmd == "sel":
        reply = toggle(lambda: sources.selection(primary=True))
    elif cmd == "clip":
        reply = toggle(lambda: sources.selection(primary=False))
    elif cmd is None:
        reply = request("say", text=sys.stdin.read())
    elif len(args) == 1 and Path(cmd).is_file():
        reply = request("say", text=sources.read_file(cmd, pages))
    else:
        reply = request("say", text=" ".join(args))
    if not reply.get("ok"):
        raise SystemExit("r4u: " + reply.get("error", "failed"))


if __name__ == "__main__":
    main()
