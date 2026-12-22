"""read4ud: keeps the voice loaded and plays speech. The r4u CLI talks to it with one JSON line
per request over 127.0.0.1; a random token in a user-only state file keeps other users out."""
import json
import os
import queue
import secrets
import socketserver
import sys
import threading

import numpy as np
from pathlib import Path

from . import config, engines
from .textprep import language, script

BLOCK = 2400  # samples per write (0.1 s at 24 kHz): how fast stop and pause react


def state_file() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return config.home(base) / "daemon.json"


class Speaker:
    def __init__(self, profile="live"):
        self._profile = profile
        self._engines = {}  # one per language, loaded on first use
        self._synth_lock = threading.Lock()  # one synth at a time; engines aren't thread-safe
        self._gen = 0                        # bumped on every say/stop; old playback sees it and quits
        self._running = threading.Event()
        self._running.set()
        self.current = ""
        self.speaking = False

    def _load(self, lang: str):
        v = config.voice(self._profile, lang=lang)
        return engines.load(v.pop("engine"), **v)

    def engine(self, lang: str):
        with self._synth_lock:
            if lang not in self._engines:
                try:
                    self._engines[lang] = self._load(lang)
                except ImportError as e:  # extra not installed: a wrong accent beats silence
                    if lang == "en":
                        raise
                    print(f"read4ud: no {lang} voice ({e}), using the default one", file=sys.stderr)
                    self._engines[lang] = self._load("en")
            return self._engines[lang]

    def say(self, text: str) -> int:
        lang = language(text)
        parts = script(text, lang)  # (sentence, pause after it)
        self._gen += 1
        self._running.set()
        if parts:
            self.speaking = True
            threading.Thread(target=self._run, args=(self._gen, parts, lang), daemon=True).start()
        return len(parts)

    def stop(self):
        self._gen += 1
        self._running.set()
        self.speaking = False

    def pause(self):
        self._running.clear()

    def resume(self):
        self._running.set()

    def _run(self, gen: int, parts: list[str], lang: str):
        try:
            engine = self.engine(lang)
            chunks: queue.Queue = queue.Queue(maxsize=2)  # synth the next sentence while one plays

            def produce():
                for s, pause in parts:
                    if gen != self._gen:
                        break
                    with self._synth_lock:
                        audio = engine.synth(s)
                    audio = np.concatenate([audio, np.zeros(int(pause * engine.rate), audio.dtype)])
                    while gen == self._gen:
                        try:
                            chunks.put((s, audio), timeout=0.2)
                            break
                        except queue.Full:
                            pass
                try:
                    chunks.put(None, timeout=1)
                except queue.Full:  # player already quit after a stop
                    pass

            threading.Thread(target=produce, daemon=True).start()
            with _output(engine.rate) as out:
                while (item := chunks.get()) is not None and gen == self._gen:
                    self.current, audio = item
                    for i in range(0, len(audio), BLOCK):
                        self._running.wait()
                        if gen != self._gen:
                            break
                        out.write(audio[i:i + BLOCK])
        except Exception as e:  # keep the daemon alive; the CLI sees the error in `r4u status`
            self.current = f"error: {e}"
            print(f"read4ud: {e}", file=sys.stderr)
            return
        finally:
            if gen == self._gen:
                self.speaking = False
        self.current = ""


class _SilentOut:
    """READ4U_NO_AUDIO=1: no sound device (tests, CI); just takes the time the audio would."""
    def __init__(self, rate):
        self.rate = rate

    def write(self, block):
        threading.Event().wait(len(block) / self.rate)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def _output(rate: int):
    if os.environ.get("READ4U_NO_AUDIO"):
        return _SilentOut(rate)
    import sounddevice as sd
    return sd.OutputStream(samplerate=rate, channels=1, dtype="float32")


def handle(speaker: Speaker, req: dict) -> dict:
    cmd = req.get("cmd")
    if cmd == "say":
        return {"ok": True, "sentences": speaker.say(str(req.get("text", "")))}
    if cmd in ("stop", "pause", "resume"):
        getattr(speaker, cmd)()
        return {"ok": True}
    if cmd == "status":
        return {"ok": True, "speaking": speaker.speaking, "current": speaker.current}
    if cmd == "quit":
        speaker.stop()
        return {"ok": True, "quit": True}
    return {"ok": False, "error": f"unknown command {cmd!r}"}


def serve():
    token = secrets.token_hex(16)
    speaker = Speaker()

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                req = json.loads(self.rfile.readline(1 << 22))
            except ValueError:
                return
            if not secrets.compare_digest(str(req.get("token", "")), token):
                reply = {"ok": False, "error": "bad token"}
            else:
                reply = handle(speaker, req)
            self.wfile.write(json.dumps(reply).encode() + b"\n")
            if reply.get("quit"):
                threading.Thread(target=server.shutdown, daemon=True).start()

    socketserver.ThreadingTCPServer.daemon_threads = True
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    path = state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # token: owner only
    with os.fdopen(fd, "w") as f:
        json.dump({"port": server.server_address[1], "token": token, "pid": os.getpid()}, f)
    try:
        server.serve_forever()
    finally:
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    serve()
