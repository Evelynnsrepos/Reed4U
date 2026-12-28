"""read4ud: keeps the voice loaded and plays speech. The r4u CLI talks to it with one JSON line
per request over 127.0.0.1; a random token in a user-only state file keeps other users out."""
import faulthandler
import json
import os
import queue
import re
import secrets
import socketserver
import subprocess
import sys
import threading
import time
import zlib
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import card, config, engines
from .textprep import HEADING, chapter, language

BLOCK = 2400  # samples per write (0.1 s at 24 kHz): how fast stop and pause react
PATIENCE = 60  # seconds to wait for the next page of a comic


def state_file(shared: bool = False) -> Path:
    """shared: the usual setup's, also in an app's own one."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return (base / "read4u" if shared else config.home(base)) / "daemon.json"


def keep_log():
    """Without a terminal, errors go to log.txt next to daemon.json, also those of a driver that takes the program down."""
    if sys.stderr and sys.stderr.isatty():
        return
    path = state_file().with_name("log.txt")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        old = path.exists() and path.stat().st_size > 1 << 20
        log = os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if old else os.O_APPEND), 0o600), "a", buffering=1, encoding="utf-8", errors="replace")
        print(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')} {' '.join(sys.argv[:1])} {os.getpid()}", file=log)
        if sys.stderr:
            os.dup2(log.fileno(), sys.stderr.fileno())  # drivers write there directly
        else:
            sys.stderr = log
        faulthandler.enable(log)
        sys._read4u_log = log  # faulthandler needs it open
    except (OSError, ValueError):
        pass


@dataclass
class Doc:
    """One thing to read: a selection, a file, a page."""
    parts: list            # (sentence, pause after it)
    lang: str = "en"
    title: str = ""
    key: str = ""          # the file or address, to go on where it stopped; empty: not kept
    starts: list = field(default_factory=list)  # the first sentence of each chapter
    feel: dict = field(default_factory=dict)    # comics: sentence -> its bubble, mood and sound (see comic.script)
    growing: float = 0     # until when more may come: a comic is sent page by page
    audio: dict = field(default_factory=dict)  # the sentences around the current one, so going back is instant


def make_doc(chapters: list[dict], title: str = "", key: str = "") -> Doc:
    lang, skip, parts = language("\n".join(c["text"][:4000] for c in chapters[:5])), config.skip(), []
    starts = []
    feel, effects = {}, config.load()["effects"]
    for c in chapters:
        starts.append(len(parts))
        if "bubbles" in c:
            from . import comic
            for text, pause, how in comic.script(c["bubbles"], lang, skip, effects):
                feel[len(parts)] = {**how, "at": [c.get("page", 0), how["at"]]}
                parts.append((text, pause))
            continue
        name, lines = chapter(c["title"], c["text"], lang, skip)
        parts += ([(name, HEADING)] if name else []) + lines
    return Doc(parts, lang, title, key, starts, feel)


class Places:
    """Where you stopped in each file, by path. Only the number of the sentence and a checksum of it are
    kept; when the file has changed, the sentence is looked for again."""
    KEEP = 200
    SHORT = 10  # sentences: such a text just starts over

    def __init__(self):
        self.path = state_file().with_name("places.json")

    def _all(self) -> dict:
        try:
            got = json.loads(self.path.read_text(encoding="utf-8"))
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            return {}

    @staticmethod
    def _sum(sentence: str) -> int:
        return zlib.crc32(sentence.encode())

    def find(self, doc: Doc) -> int:
        i, checksum = self._all().get(doc.key) or (0, 0)
        if not i or (i < len(doc.parts) and self._sum(doc.parts[i][0]) == checksum):
            return i
        same = [n for n, (s, _) in enumerate(doc.parts) if self._sum(s) == checksum]
        return min(same, key=lambda n: abs(n - i), default=0)

    def keep(self, doc: Doc, i: int | None):
        """None: read to the end, so it starts over next time."""
        if not doc.key or len(doc.parts) < self.SHORT:
            return
        got = self._all()
        got.pop(doc.key, None)
        if i:
            got[doc.key] = [i, self._sum(doc.parts[i][0])]
        tmp = self.path.with_name("places.json.tmp")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump(dict(list(got.items())[-self.KEEP:]), f)
        os.replace(tmp, self.path)


class Speaker:
    def __init__(self, profile="live"):
        self._profile = profile
        self._engines = {}  # one per language, loaded on first use
        self._stand_ins = set()  # languages the English voice reads, for want of their own
        self._synth_lock = threading.Lock()  # one synth at a time; engines aren't thread-safe
        self._lock = threading.RLock()       # the fields below change together
        self._gen = 0                        # bumped on every say/stop/skip; old playback sees it and quits
        self._running = threading.Event()
        self._running.set()
        self.doc = None
        self.index = 0
        self.queue: list[Doc] = []
        self.places = Places()
        self.speed = config.speed()
        self.gain = 1.0      # louder or softer, for `r4u orca`
        self._played = 0.0   # seconds of the current sentence that have been heard
        self._words = []     # [(seconds, word number)] of the current sentence
        self.current = ""
        self.speaking = False
        self.sleep = None    # when to pause: a time.monotonic(), or "end" of the chapter

    def _load(self, lang: str):
        v = config.voice(self._profile, lang=lang)
        self._engines = {k: e for k, e in self._engines.items() if engines.beside(e, v)}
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
                    self._stand_ins.add(lang)
            return self._engines[lang]

    def let_go(self):
        """Another program needs the graphics card. The next reading loads the voice again."""
        self._engines = {}
        if self.doc:
            self.doc.audio = {}

    @property
    def paused(self) -> bool:
        return self.speaking and not self._running.is_set()

    def say(self, doc: Doc, start_over=False, queue=False) -> dict:
        with self._lock:
            if queue and self.speaking:
                if doc.parts:
                    self.queue.append(doc)
                return {"sentences": len(doc.parts), "queued": len(self.queue)}
            self.stop()
            self._sleepy()  # a timer that ran out while it was quiet is over
            if start_over:
                self.places.keep(doc, None)
            return {"sentences": len(doc.parts), "from": self._begin(doc) if doc.parts else 0}

    def more(self, key: str, chapters: list[dict], done: bool) -> dict:
        """The next pages of something that was begun already."""
        with self._lock:
            doc = next((d for d in [self.doc if self.speaking else None, *self.queue] if d and d.growing and d.key == key), None)
            if not doc:
                return {"gone": True}
            new, n = make_doc(chapters), len(doc.parts)
            doc.feel |= {n + i: how for i, how in new.feel.items()}
            doc.starts += [n + i for i in new.starts]
            doc.parts += new.parts
            doc.growing = 0 if done else time.monotonic() + PATIENCE
            return {}

    def _begin(self, doc: Doc) -> int:
        self.doc = doc
        i = self.places.find(doc) if doc.key else 0
        self._play(i)
        return i

    def next_doc(self):
        """What waits in the queue, or silence."""
        with self._lock:
            if self.queue:
                self._begin(self.queue.pop(0))
            else:
                self.stop()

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
            self.queue.clear()
            if self.sleep == "end":
                self.sleep = None

    def pause(self):
        self._running.clear()

    def resume(self):
        self._sleepy()  # awake again
        self._running.set()

    def _sleepy(self, chapter_over=False) -> bool:
        """Is it time to sleep? Says so once."""
        due = chapter_over if self.sleep == "end" else self.sleep is not None and time.monotonic() >= self.sleep
        if due:
            self.sleep = None
        return due

    def skip(self, by: int):
        """by sentences, back or forward; past the end comes the next in the queue."""
        with self._lock:
            if not self.speaking:
                return
            i = max(0, self.index + by)
            if i >= len(self.doc.parts) and self.doc.growing:
                return  # the next page isn't there yet
            if i < len(self.doc.parts):
                self._play(i)
            else:
                self.places.keep(self.doc, None)
                self.next_doc()

    def set_speed(self, speed: float):
        with self._lock:
            self.speed = min(max(speed, .5), 4.0)
            if self.speaking:
                self.doc.audio = {}  # made at the old speed
                self._play(self.index)

    def retune(self):
        """A voice was adjusted: use it from the current sentence on, without loading the voice again."""
        for lang, engine in list(self._engines.items()):
            engine.tune = config.voice(self._profile, lang="en" if lang in self._stand_ins else lang).get("tune", {})
        self.set_speed(self.speed)

    def _synth(self, engine, doc: Doc, i: int, gen: int):
        speed, kept = self.speed, doc.audio
        with self._synth_lock:
            if gen != self._gen:
                return None
            if i not in kept:
                sentence, how = doc.parts[i][0], doc.feel.get(i, {})
                if how.get("sound"):
                    from . import sounds
                    audio, words = sounds.make(how["sound"], engine.rate, sounds.times(sentence)), []
                else:
                    audio, words = engines.speak(engine, sentence, speed, lang=doc.lang, mood=how.get("mood"))
                starts = [m.start() for m in re.finditer(r"\S+", sentence)]
                words = [(t, bisect_right(starts, at) - 1) for t, at in words]  # position -> word number
                silence = np.zeros(int(engines.pause(engine, doc.parts[i][1]) / speed * engine.rate), audio.dtype)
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
                    i = first - 1
                    while True:
                        i += 1
                        while i >= len(doc.parts) and time.monotonic() < doc.growing and gen == self._gen:
                            time.sleep(.05)
                        if i >= len(doc.parts) or gen != self._gen:
                            break
                        audio = self._synth(engine, doc, i, gen)
                        while gen == self._gen:
                            try:
                                chunks.put((i, audio), timeout=0.2)
                                break
                            except queue.Full:
                                pass
                        if gen != self._gen:
                            break
                except (Exception, SystemExit) as e:  # reaches the player below, or it would wait forever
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
                    if isinstance(item, BaseException):
                        raise item
                    i, (audio, words) = item
                    with self._lock:
                        if gen != self._gen:
                            break
                        self.index, self.current = i, doc.parts[i][0]
                        self._played, self._words = 0.0, words
                        if i != first and self._sleepy(i in doc.starts):
                            self.pause()  # before this sentence, so `resume` goes on right here
                        self.begins(doc, i)
                    for at in range(0, len(audio), BLOCK):
                        self._running.wait()
                        if gen != self._gen:
                            break
                        out.write(audio[at:at + BLOCK] * self.gain)
                        self._played = (at + BLOCK) / engine.rate - latency
                if gen != self._gen:
                    out.abort()  # drop what is still buffered: stop and skip should feel instant
        except (Exception, SystemExit) as e:  # keep the daemon alive; the CLI sees the error in `r4u status`
            print(f"read4ud: {e}", file=sys.stderr)
            with self._lock:
                if gen == self._gen:
                    self.failed(e)
            return
        with self._lock:
            if gen == self._gen:
                self.places.keep(doc, None)
                asleep = self._sleepy(True)
                self.next_doc()
                if asleep and self.speaking:
                    self.pause()

    def failed(self, e):
        self.current, self.speaking = f"error: {e}", False
        try:  # a hotkey has no terminal to show the error in; the reason may quote the text, so it stays in the window and `r4u status`
            subprocess.Popen(["notify-send", "-a", "Read4U", "Read4U could not read that", "Open Read4U to see why."],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:  # no notify-send here
            pass

    def begins(self, doc: Doc, i: int):
        """A sentence starts to play."""
        try:
            self.places.keep(doc, i)
        except OSError as e:  # a full disk is no reason to stop reading
            print(f"read4ud: can't keep the place: {e}", file=sys.stderr)

    def status(self) -> dict:
        with self._lock:
            word = bisect_right(self._words, (self._played, 1 << 30)) - 1  # -1: this voice has no word timing
            return {"speaking": self.speaking, "loading": self.speaking and not self.paused and not self._played, "paused": self.paused, "current": self.current, "speed": self.speed,
                    "title": self.doc.title if self.speaking else "", "i": self.index, "key": self.doc.key if self.speaking else "",
                    "at": self.doc.feel.get(self.index, {}).get("at") if self.speaking else None,  # comics: [page, bubble]
                    "word": self._words[max(word, 0)][1] if self._words else None,
                    "n": len(self.doc.parts) if self.speaking else 0,
                    "sleep": self.sleep if self.sleep in (None, "end") else max(0, -int(-(self.sleep - time.monotonic()) // 60)),
                    "queue": [d.title or d.parts[0][0] for d in self.queue]}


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
        chapters = req.get("chapters") or [{"title": "", "text": str(req.get("text", ""))}]
        doc = make_doc(chapters, str(req.get("title", "")), str(req.get("key", "")))
        if req.get("growing"):
            doc.growing = time.monotonic() + PATIENCE
        return {"ok": True, **speaker.say(doc, bool(req.get("start_over")), bool(req.get("queue")))}
    if cmd == "more":
        return {"ok": True, **speaker.more(str(req.get("key", "")), req.get("chapters") or [], bool(req.get("done")))}
    if cmd in ("stop", "pause", "resume"):
        getattr(speaker, cmd)()
        return {"ok": True}
    if cmd in ("next", "back"):
        speaker.skip(1 if cmd == "next" else -1)
        return {"ok": True}
    if cmd == "queue":  # what: "next" goes on with the next one, "clear" empties it
        if req.get("what") == "next" and speaker.speaking:
            speaker.next_doc()
        elif req.get("what") == "clear":
            speaker.queue.clear()
        return {"ok": True}
    if cmd == "sleep":  # after: minutes, "end" (of the chapter) or "off"
        after = req.get("after")
        speaker.sleep = "end" if after == "end" else None if after == "off" else time.monotonic() + 60 * float(after)
        return {"ok": True}
    if cmd == "speed":
        speaker.set_speed(float(req["speed"]))
        return {"ok": True}
    if cmd == "tune":
        speaker.retune()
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
                req = json.loads(self.rfile.readline(1 << 26))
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
    threading.Thread(target=card.lend, args=(speaker._synth_lock, lambda: speaker.speaking, speaker.let_go), daemon=True).start()
    try:
        server.serve_forever()
    finally:
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    keep_log()
    serve()
