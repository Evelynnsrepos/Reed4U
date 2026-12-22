"""Read4U as a voice for Orca and everything else that speaks through Speech Dispatcher.

`r4u orca on` puts a small starter script where Speech Dispatcher (0.12 or newer) looks for a person's own modules.
Speech Dispatcher runs it, which is `r4u orca module`: commands come in on stdin, answers and events go out on
stdout (src/modules/module_process.c in its source is the reference)."""
import os
import re
import shlex
import shutil
import sys
import threading
import unicodedata
from functools import lru_cache
from html import unescape
from pathlib import Path

from . import config
from .daemon import Doc, Speaker
from .textprep import script

LONGEST = 120  # characters at a time: shorter than for reading, so a screen reader starts talking sooner
# language -> how Speech Dispatcher writes it
TAGS = {"en": "en-US", "de": "de-DE", "es": "es-ES", "fr": "fr-FR", "it": "it-IT", "pt": "pt-BR", "hi": "hi-IN", "ja": "ja-JP", "zh": "zh-CN"}


def starter() -> Path:
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    data.mkdir(parents=True, exist_ok=True)  # it looks in "share/../libexec", so share has to be there
    return data.parent / "libexec" / "speech-dispatcher-modules" / "sd_read4u"


def main(args: list[str]):
    if args == ["module"]:
        return module()
    if sys.platform != "linux":
        raise SystemExit("r4u: Speech Dispatcher and Orca are for Linux")
    p = starter()
    if args == ["on"]:
        # the r4u on PATH, not the one in this Python environment: on NixOS that one lacks its libraries
        ours = os.path.realpath(Path(sys.prefix) / "bin")
        path = os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep) if os.path.realpath(d) != ours)
        exe = shutil.which("r4u", path=path)
        run = shlex.quote(exe) if exe else f"{shlex.quote(sys.executable)} -m read4u.cli"
        extras = os.environ.get("READ4U_EXTRA")  # Speech Dispatcher starts without your shell's settings
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("#!/bin/sh\n" + (f"export READ4U_EXTRA={shlex.quote(extras)}\n" if extras else "") + f"exec {run} orca module\n")
        p.chmod(0o755)
        print("Read4U is now a voice for screen readers. Log out and in, then choose it in Orca: Preferences, Voice,\n"
              "Speech synthesizer: read4u. Try it with: spd-say -o read4u Hello")
    elif args == ["off"]:
        p.unlink(missing_ok=True)
        print("Read4U is no longer offered to screen readers. Log out and in to finish.")
    elif not args:
        print("on" if p.exists() else "off")
    else:
        raise SystemExit("r4u: r4u orca, r4u orca on or r4u orca off")


def spell(ch: str) -> str:
    """One character as its name: "A", "comma", "left parenthesis". shortcut: signs have English names only."""
    if ch.isalnum():
        return ch.upper() if len(ch.upper()) == 1 else ch
    return {" ": "space", ".": "dot", "-": "dash", "_": "underscore", "/": "slash", "\n": "new line", "\t": "tab"}.get(
        ch) or unicodedata.name(ch, "symbol").lower().replace("-", " ")


def parse(kind: str, text: str, lang: str) -> tuple[list, dict]:
    """(the parts to say, {number of a part: the index marks before it})"""
    if kind == "CHAR":
        text = "space" if text == "space" else ", ".join(map(spell, text))
    elif kind in ("KEY", "SOUND_ICON"):  # "shift_a", "Return", "dialog-error"
        text = spell(text) if len(text) == 1 else re.sub(r"(?<=\w)[_-](?=\w)", " ", text)
    elif "<speak" in text:
        parts, marks = [], {}
        for n, piece in enumerate(re.split(r"<mark\s+name=[\"']([^\"']*)[\"']\s*/>", text)):
            if n % 2:
                marks.setdefault(len(parts), []).append(piece)
            else:
                parts += _said(unescape(re.sub(r"<[^>]*>", "", piece)), lang)
        return parts, marks
    return _said(text, lang), {}


def _said(text: str, lang: str) -> list:
    parts = script(text, lang, longest=LONGEST)
    if not parts and 0 < len(text.strip()) <= 3:  # only signs: nothing `script` would read
        parts = script(", ".join(map(spell, text.strip())), lang)
    return [(s, min(pause, .15)) for s, pause in parts[:-1]] + [(s, 0) for s, _ in parts[-1:]]


class Voice(Speaker):
    """The daemon's speaker, telling Speech Dispatcher how far it is."""

    def __init__(self, tell):
        super().__init__()
        self.tell, self.marks, self.settings = tell, {}, {}
        self.message = lru_cache(256)(self._message)  # letters and menu words come back all the time: keep their sound

    def set(self, settings: dict):
        self.settings.update(settings)
        label = self.settings.get("synthesis_voice", "NULL")
        profile = "live" if label == "NULL" else label
        if profile != self._profile:
            self.stop()
            with self._synth_lock:
                self._profile, self._engines = profile, {}
            self.message.cache_clear()

    def _message(self, kind: str, text: str, lang: str, speed: float) -> tuple[Doc, dict]:
        parts, marks = parse(kind, text, lang)
        return Doc(parts, lang), marks

    def speak(self, kind: str, text: str):
        lang = self.settings.get("language", "en")[:2].lower()
        lang = lang if lang in TAGS else "en"
        rate = min(max(int(self.settings.get("rate", 0)), -100), 100)
        with self._lock:
            super().stop()
            self.speed = min(max(config.speed() * 3 ** (rate / 100), .5), 4.0)  # 100 is three times as fast
            self.gain = min(max((int(self.settings.get("volume", 100)) + 100) / 200, 0), 1)
            doc, marks = self.message(kind, text, lang, self.speed)
            self.marks = dict(marks)
            self.tell("200 OK SPEAKING")
            self.tell("701 BEGIN")
            if doc.parts:
                self.say(doc)
            else:
                self._marks_until(1 << 30)
                self.tell("702 END")

    def _marks_until(self, i: int):
        for at in sorted(k for k in self.marks if k <= i):
            for name in self.marks.pop(at):
                self.tell(f"700-{name}\n700 INDEX MARK")

    def begins(self, doc: Doc, i: int):
        self._marks_until(i)

    def next_doc(self):
        self._marks_until(1 << 30)
        super().stop()
        self.tell("702 END")

    def failed(self, e):
        self.speaking = False  # no notification: Orca would read it out, fail again and so on
        self.tell("702 END")  # without it Speech Dispatcher would wait forever

    def halt(self, event: str):
        with self._lock:
            if self.speaking:
                super().stop()
                self.tell(event)


def voices() -> list[str]:
    from . import ui
    own = [(label, "en") for label in config.load()["voices"]]
    kokoro = [(f"kokoro:{v}", "en") for v in ui.KOKORO] + [(f"kokoro:{v}", lang) for lang, some in ui.KOKORO_MORE.items() for v in some]
    return [f"200-{label}\t{'en-GB' if label.startswith('kokoro:b') else TAGS[lang]}\tnone" for label, lang in own + kokoro]


def module():
    # everything else that prints (Kokoro, torch, downloads) goes to the log: stdout is for the protocol
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    lines = iter(sys.stdin.buffer.readline, b"")

    writing = threading.Lock()

    def tell(text: str):
        with writing:
            out.write(text + "\n")
            out.flush()

    def block() -> list[str]:
        """The lines up to a single dot; one that starts with a dot comes doubled."""
        got = []
        for raw in lines:
            line = raw.decode("utf-8", "replace").rstrip("\n")
            if line == ".":
                break
            got.append(line[1:] if line.startswith("..") else line)
        return got

    voice = None
    for raw in lines:
        cmd = raw.decode("utf-8", "replace").strip()
        if cmd == "INIT":
            voice = Voice(tell)  # the model itself loads with the first words: most programs never say any
            tell("299-Read4U is ready.\n299 OK LOADED SUCCESSFULLY")
        elif cmd == "QUIT":
            tell("210 OK QUIT")
            break
        elif voice is None:
            tell("300 ERR UNKNOWN COMMAND")
        elif cmd in ("AUDIO", "LOGLEVEL"):
            tell(f"207 OK RECEIVING {cmd} SETTINGS")
            block()
            tell("203 OK AUDIO INITIALIZED" if cmd == "AUDIO" else "203 OK LOGLEVEL SET")
        elif cmd == "SET":
            tell("203 OK RECEIVING SETTINGS")
            voice.set(dict(line.split("=", 1) for line in block() if "=" in line))
            tell("203 OK SETTINGS RECEIVED")
        elif cmd in ("SPEAK", "CHAR", "KEY", "SOUND_ICON"):
            tell("202 OK RECEIVING MESSAGE")
            voice.speak(cmd, "\n".join(block()).strip("\n"))
        elif cmd == "STOP":
            voice.halt("703 STOP")
        elif cmd == "PAUSE":  # to go on, Speech Dispatcher sends the rest again, from the last index mark
            voice.halt("704 PAUSE")
        elif cmd == "LIST VOICES":
            tell("\n".join(voices()) + "\n200 OK VOICE LIST SENT")
        else:
            tell("300 ERR UNKNOWN COMMAND")
    out.flush()
    os._exit(0)  # a voice in the middle of a sentence shouldn't hold up the logout
