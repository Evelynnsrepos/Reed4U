"""read4ud: keeps the voice loaded and plays speech. The r4u CLI talks to it with one JSON line
per request over 127.0.0.1; a random token in a user-only state file keeps other users out."""
import json
import os
import queue
import re
import secrets
import socketserver
import sys
import threading
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import config, engines
from .textprep import language, script

BLOCK = 2400  # samples per write (0.1 s at 24 kHz): how fast stop and pause react


def state_file() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return config.home(base) / "daemon.json"


@dataclass
class Doc:
    """One thing to read: a selection, a file, a page."""
    parts: list            # (sentence, pause after it)
    lang: str = "en"
    title: str = ""
    audio: dict = field(default_factory=dict)  # the sentences around the current one, so going back is instant


class Speaker:
    def __init__(self, profile="live"):
        self._profile = profile
        self._engines = {}  # one per language, loaded on first use
        self._synth_lock = threading.Lock()  # one synth at a time; engines aren't thread-safe
        self._lock = threading.RLock()       # the fields below change together
        self._gen = 0                        # bumped on every say/stop/skip; old playback sees it and quits
        self._running = threading.Event()
        self._running.set()
        self.doc = None
        self.index = 0
        self.speed = config.speed()
        self._played = 0.0   # seconds of the current sentence that have been heard
        self._words = []     # [(seconds, word number)] of the current sentence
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

    @property
    def paused(self) -> bool:
        return self.speaking and not self._running.is_set()

    def say(self, text: str, title: str = "") -> int:
        lang = language(text)
        doc = Doc(script(text, lang), lang, title)
        with self._lock:
            self.stop()
            if doc.parts:
                self.doc = doc
                self._play(0)
        return len(doc.parts)

    def _play(self, i: int):
        """(Re)start the current doc at sentence i."""
        self._gen += 1
        self.index = i
        self.current = self.doc.parts[i][0]
        self._played, self._words = 0.0, []
        self.speaking = True
        threading.Thread(target=self._run, args=(self._gen, self.doc, i), daemon=True).start()

    def stop(self):
        with self._lock:
            self._gen += 1
            self._running.set()
            self.speaking = False
            self.current = ""

    def pause(self):
        self._running.clear()

    def resume(self):
        self._running.set()

    def skip(self, by: int):
        """by sentences, back or forward; past the end it stops."""
        with self._lock:
            if not self.speaking:
                return
            i = max(0, self.index + by)
            if i < len(self.doc.parts):
                self._play(i)
            else:
                self.stop()

    def set_speed(self, speed: float):
        with self._lock:
            self.speed = min(max(speed, .5), 4.0)
            if self.speaking:
                self.doc.audio = {}  # made at the old speed
                self._play(self.index)

    def _synth(self, engine, doc: Doc, i: int, gen: int):
        speed, kept = self.speed, doc.audio
        with self._synth_lock:
            if gen != self._gen:
                return None
            if i not in kept:
                sentence = doc.parts[i][0]
                audio, words = engines.speak(engine, sentence, speed)
                starts = [m.start() for m in re.finditer(r"\S+", sentence)]
                words = [(t, bisect_right(starts, at) - 1) for t, at in words]  # position -> word number
                silence = np.zeros(int(doc.parts[i][1] / speed * engine.rate), audio.dtype)
                kept[i] = np.concatenate([audio, silence]), words
                for old in [k for k in kept if abs(k - i) > 5]:
                    del kept[old]
            return kept[i]

    def _run(self, gen: int, doc: Doc, first: int):
        try:
            engine = self.engine(doc.lang)
            chunks: queue.Queue = queue.Queue(maxsize=2)  # synth the next sentence while one plays

            def produce():
                item = None
                try:
                    for i in range(first, len(doc.parts)):
                        audio = self._synth(engine, doc, i, gen)
                        while gen == self._gen:
                            try:
                                chunks.put((i, audio), timeout=0.2)
                                break
                            except queue.Full:
                                pass
                        if gen != self._gen:
                            break
                except Exception as e:  # reaches the player below, or it would wait forever
                    item = e
                while True:  # the end mark; a player that quit after a stop no longer takes it
                    try:
                        return chunks.put(item, timeout=0.2)
                    except queue.Full:
                        if gen != self._gen:
                            return

            threading.Thread(target=produce, daemon=True).start()
            with _output(engine.rate) as out:
                latency = getattr(out, "latency", 0)  # written, but not heard yet
                while (item := chunks.get()) is not None:
                    if isinstance(item, Exception):
                        raise item
                    i, (audio, words) = item
                    with self._lock:
                        if gen != self._gen:
                            break
                        self.index, self.current = i, doc.parts[i][0]
                        self._played, self._words = 0.0, words
                    for at in range(0, len(audio), BLOCK):
                        self._running.wait()
                        if gen != self._gen:
                            break
                        out.write(audio[at:at + BLOCK])
                        self._played = (at + BLOCK) / engine.rate - latency
                if gen != self._gen:
                    out.abort()  # drop what is still buffered: stop and skip should feel instant
        except Exception as e:  # keep the daemon alive; the CLI sees the error in `r4u status`
            print(f"read4ud: {e}", file=sys.stderr)
            with self._lock:
                if gen == self._gen:
                    self.current, self.speaking = f"error: {e}", False
            return
        with self._lock:
            if gen == self._gen:
                self.speaking, self.current = False, ""

    def status(self) -> dict:
        with self._lock:
            word = bisect_right(self._words, (self._played, 1 << 30)) - 1  # -1: this voice has no word timing
            return {"speaking": self.speaking, "paused": self.paused, "current": self.current, "speed": self.speed,
                    "title": self.doc.title if self.speaking else "", "i": self.index,
                    "word": self._words[max(word, 0)][1] if self._words else None,
                    "n": len(self.doc.parts) if self.speaking else 0}


class _SilentOut:
    """READ4U_NO_AUDIO=1: no sound device (tests, CI); just takes the time the audio would."""
    def __init__(self, rate):
        self.rate = rate

    def write(self, block):
        threading.Event().wait(len(block) / self.rate)

    def abort(self):
        pass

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
        return {"ok": True, "sentences": speaker.say(str(req.get("text", "")), str(req.get("title", "")))}
    if cmd in ("stop", "pause", "resume"):
        getattr(speaker, cmd)()
        return {"ok": True}
    if cmd in ("next", "back"):
        speaker.skip(1 if cmd == "next" else -1)
        return {"ok": True}
    if cmd == "speed":
        speaker.set_speed(float(req["speed"]))
        return {"ok": True}
    if cmd == "status":
        return {"ok": True, **speaker.status()}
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
    if sys.platform == "linux":
        from . import mpris
        threading.Thread(target=mpris.run, args=(speaker,), daemon=True).start()
    try:
        server.serve_forever()
    finally:
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    serve()
