"""Books that are being made: every finished sentence goes to the disk at once, so stopping, a crash or switching
the computer off costs one sentence. Making the same thing again goes on where it stopped."""
import hashlib
import io
import json
import os
import shutil
import time
import zlib
from pathlib import Path

import numpy as np

from . import card, config
from .daemon import state_file
from .textprep import respell

KEEP = 30 * 86400  # seconds; for apps' chapters, which nobody sees in the window


class Stopped(Exception):
    pass


class Paused(Exception):
    """Raised out of the work, so that nothing holds on to the voice and engines.free() can give the graphics card back."""


def _pause_file() -> Path:  # one for all apps' setups: they share the graphics card
    return state_file(shared=True).with_name("books-paused")


def paused() -> bool:
    return _pause_file().exists()


def pause(on: bool):
    """Every r4u that is making a book, whoever started it, stops after its sentence or goes on."""
    if on:
        _pause_file().parent.mkdir(parents=True, exist_ok=True)
        _pause_file().touch()
    else:
        _pause_file().unlink(missing_ok=True)


def held_up() -> bool:
    """Should a book let go of its voice: paused, or someone wants to hear another voice now?"""
    return paused() or card.held() and card.wanted("live")


def making() -> list[dict]:
    """The books that are being made right now, whoever started them. The one of a program that is gone is not locked any more."""
    out = []
    for path in state_file(shared=True).with_name("making").glob("*.json"):
        try:
            with open(path, "r+b") as f:
                gone = card.grab(f)
                if not gone:
                    out.append({"pid": int(path.stem), **json.loads(f.read())})
            if gone:
                path.unlink(missing_ok=True)
        except (OSError, ValueError):  # it is being written
            pass
    return out


def duration(seconds: int) -> str:
    minutes = max(1, round(seconds / 60))
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def home() -> Path:
    return state_file().with_name("unfinished")


def flush(f):
    f.flush()
    os.fsync(f.fileno())  # or a power cut leaves an empty file under the final name


def _put(path: Path, data: bytes):
    tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
    with open(tmp, "wb") as f:
        f.write(data)
        flush(f)
    os.replace(tmp, path)


class Book:
    """What is done of one book (or chapter). It has its own folder, named after the text and the voice."""
    # shortcut: two programs making the same book at once both do all the work, add a lock if that ever happens.
    def __init__(self, folder: Path, lines: list = (), title: str = ""):
        self.folder, self.lines, self.title = folder, lines, title
        self.fresh = self.letters = 0  # sentences spoken in this run, and how long they are together, without the first
        self.spent = 0.0               # seconds they took
        self.file = None

    def left(self, i: int) -> int | None:
        """Seconds until it is done, when sentence i comes next. None: too early to say."""
        if self.fresh < 5:
            return None
        return int(sum(len(s) for s, _ in self.lines[i:]) * self.spent / self.letters)

    def tell(self, i: int, waiting: bool = False):
        """For `making`: sentence i comes next."""
        path = state_file(shared=True).with_name("making") / f"{os.getpid()}.json"
        try:
            if not (self.file and path.exists()):
                path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                self.file = open(path, "wb", buffering=0)
                card.grab(self.file)
            data = json.dumps({"id": self.folder.name, "title": self.title, "done": i, "total": len(self.lines),
                               "left": self.left(i), "waiting": waiting}).encode()
            self.file.seek(0)
            self.file.write(data)
            self.file.truncate()
        except OSError:  # a full disk; only nobody sees how far it is
            pass

    def wait(self, stop=lambda: False, big: bool = False):
        """Until this book may go on, or `stop` says so. big: its voice needs the graphics card for itself."""
        at = self.done()
        while not stop():
            if not held_up() and (not big or card.take("book")):
                return self.tell(at)
            self.tell(at, waiting=True)
            time.sleep(.5)

    @classmethod
    def of(cls, voice: dict, lines: list, **job):
        """voice: from config.voice(). job: what `r4u setup` needs to go on without the file; without it the book isn't listed."""
        sound = {k: v for k, v in voice.items() if k not in ("device", "threads")}  # those change only how fast it is
        clips = [os.path.getmtime(p) for k in ("ref", "lora") if voice.get(k) and os.path.exists(p := os.path.expanduser(voice[k]))]
        name = hashlib.sha256(json.dumps([sound, clips, lines], sort_keys=True).encode()).hexdigest()[:24]
        for old in home().glob("*"):
            try:
                if not (old / "job.json").exists() and time.time() - old.stat().st_mtime > KEEP:
                    shutil.rmtree(old, ignore_errors=True)
            except OSError:  # another r4u was quicker
                pass
        book = cls(home() / name, lines, job.get("title", ""))
        try:
            book.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            if job:
                _put(book.folder / "job.json", json.dumps({**job, "lines": lines}).encode())
        except OSError:  # a full disk: it can still be made, only not in two goes
            pass
        return book

    def done(self) -> int:
        return len({f.name.partition("-")[0] for f in self.folder.glob("*.flac")})

    def say(self, engine, i: int, sentence: str, gpu_limit: int = 100) -> np.ndarray:
        """Sentence i, from the disk if it was made before."""
        import soundfile
        from .engines import speak
        if not sentence:
            return np.zeros(0, np.float32)
        spoken = respell(sentence, config.sayings())[0]  # a word that is said differently by now is made again
        path = self.folder / f"{i}-{zlib.crc32(spoken.encode()):08x}.flac"
        try:
            audio, rate = soundfile.read(path, dtype="float32")
            if rate == engine.rate:
                return audio
        except (OSError, RuntimeError):  # not made yet, or damaged
            pass
        self.tell(i)
        start = time.monotonic()
        audio = np.clip(speak(engine, sentence, gpu_limit=gpu_limit)[0], -1, 1)
        if self.fresh:  # the first one also waits for the voice to warm up
            self.letters, self.spent = self.letters + len(sentence), self.spent + time.monotonic() - start
        self.fresh += 1
        if len(audio):
            data = io.BytesIO()
            soundfile.write(data, audio, engine.rate, format="FLAC", subtype="PCM_16")
            try:
                _put(path, data.getvalue())
            except OSError:  # as above
                pass
        return audio

    def forget(self):
        shutil.rmtree(self.folder, ignore_errors=True)


def job(name: str) -> tuple[Book, dict]:
    for path in home().glob("*/job.json"):  # compared, not joined: the name comes from the page
        if path.parent.name == name:
            got = json.loads(path.read_text(encoding="utf-8"))
            return Book(path.parent, got["lines"], got["title"]), got
    raise ValueError("This book is not there any more.")


def listed() -> list[dict]:
    """The books someone can go on with, the last one first."""
    out = []
    for path in sorted(home().glob("*/job.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            got = json.loads(path.read_text(encoding="utf-8"))
            out.append({"id": path.parent.name, "title": got["title"], "done": Book(path.parent).done(),
                        "total": sum(1 for s, _ in got["lines"] if s)})
        except (OSError, ValueError, KeyError):
            pass
    return out
