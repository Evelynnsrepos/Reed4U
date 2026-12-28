"""r4u watch: auto read for games. Draw a box where the game shows its text (look.qml); from then on every new text
in it is read by itself. Nothing lies over the game, so clicks and keys stay with it. Run again: off."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from difflib import SequenceMatcher
from pathlib import Path

from .daemon import state_file

AGAIN = 120  # seconds a text has to be gone from the screen before it is read again
EVERY = .4  # seconds between two looks
END = tuple(".!?…。！？\"”")


def _plain(text: str) -> str:
    """Without what changes while the text stays the same: numbers (a timer, a price) and I read as l."""
    letters = "".join(c for c in text.lower() if c.isalnum()).replace("l", "i")
    return "".join(c for c in letters if not c.isdigit()) or letters


def _same(a: str, b: str) -> bool:
    """The same text, give or take a few misread letters; one in a short word."""
    a, b = _plain(a), _plain(b)
    m, enough = SequenceMatcher(None, a, b, autojunk=False), .74 if max(len(a), len(b)) <= 8 else .85
    return m.real_quick_ratio() > enough and m.quick_ratio() > enough and m.ratio() > enough


def _part_of(text: str, heard: str) -> bool:
    """A piece of what was heard: a paragraph is not cut in the same places each time."""
    a, b = _plain(text), _plain(heard)
    if not 10 <= len(a) < len(b):
        return False
    blocks = SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
    return sum(m.size for m in blocks if m.size > 2) > .85 * len(a)


def _goes_on(heard: str, text: str) -> str:
    """What came after the part that was heard: games type their text out letter by letter."""
    n, words = len(heard.split()), text.split()
    return " ".join(words[n:]) if len(words) >= n + 2 and _same(heard, " ".join(words[:n])) else ""


def _scrap(text: str) -> bool:
    """Patterns in the picture come out as a few letters or one small word; "No." is a real answer."""
    words = text.split()
    return text.isascii() and text[-1] not in END and (max(len(_plain(w)) for w in words) < 3 or len(words) == 1 and text.islower())


class News:
    """Tells what is new in each look at the box, and new only once it holds still: a finished sentence for two
    looks, anything else for three, because a game that types its text out may be in the middle of it."""
    def __init__(self):
        self.before = {}  # the texts in the last look -> for how many looks they were there
        self.heard = []   # paragraphs that were read, with when they were last seen
        self.said = []    # the last ones

    def look(self, paras: list[dict], now: float) -> tuple[list[str], bool]:
        """(what to read, whether to let the last one finish first: it is still there)"""
        paras = [p for p in paras if not _scrap(p["text"])]
        still = {p["text"]: 1 + max((n for b, n in self.before.items() if _same(b, p["text"])
                                     and abs(len(_plain(b)) - len(_plain(p["text"]))) < 2), default=0) for p in paras}
        self.before = still
        out, wait = [], True
        for s in self.said:
            wait = wait and any(_same(s["text"], p["text"]) or _goes_on(s["text"], p["text"]) for p in paras)
        self.heard = [h for h in self.heard if now - h["seen"] < AGAIN]
        for p in paras:
            text = new = p["text"]
            if part := max((h for h in self.heard if _goes_on(h["text"], text)), key=lambda h: len(h["text"]), default=None):
                part["seen"], new = now, _goes_on(part["text"], text)
            known = [h for h in self.heard if h is not part and (_same(h["text"], new) or _part_of(new, h["text"])
                                                                 or _same(h["text"], text) and not _goes_on(h["text"], text))]
            for h in known:
                h["seen"] = now
            if known or still[text] < (2 if text[-1] in END else 3):
                continue
            out.append((new, {**p, "seen": now}))
            self.heard.append(out[-1][1])
        if out:
            self.said = [p for _, p in out]
        return [text for text, _ in out], wait


def _windows() -> tuple[int | None, dict[int, bool]] | None:
    """niri's focused window, and all windows and whether each is in front on its monitor: a game goes on being read
    while something on another monitor is used.
    shortcut: other compositors read on whatever is in front, and until it is turned off; add hyprctl/swaymsg if asked"""
    try:
        windows, spaces = (json.loads(subprocess.run(["niri", "msg", "-j", what], capture_output=True, text=True, timeout=3).stdout)
                           for what in ("windows", "workspaces"))
        front = {s["active_window_id"] for s in spaces if s["is_active"]}
        return next((w["id"] for w in windows if w["is_focused"]), None), {w["id"]: w["id"] in front for w in windows}
    except Exception:
        return None


def run(box: list[int]):
    """box: x, y, width and height on the whole desktop, in logical pixels."""
    from .cli import request
    from .look import ocr
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())
    pidfile = state_file().with_name("watch.pid")
    pidfile.parent.mkdir(parents=True, exist_ok=True)
    pidfile.write_text(str(os.getpid()))
    fd, shot = tempfile.mkstemp(prefix="r4u-watch-", suffix=".ppm", dir=os.environ.get("XDG_RUNTIME_DIR"))
    os.close(fd)
    try:
        request("say", text="Auto read is on.")
        os.nice(10)  # the game comes first; after the line above, which may start the daemon
        news, game, last, paras, failed = News(), None, b"", [], 0
        while failed < 20:
            began = time.monotonic()
            focused, windows = _windows() or (None, None)
            if windows is not None:
                game = game or focused
                if game and game not in windows:
                    return  # the game was closed
            if windows is None or windows.get(game):
                try:
                    # twice the size, as in look.py
                    subprocess.run(["grim", "-t", "ppm", "-s", "2", "-g", "{},{} {}x{}".format(*box), shot], check=True, timeout=10)
                    picture = Path(shot).read_bytes()
                    if picture != last:
                        paras, last = ocr(shot, both=True), picture
                    failed = 0
                except (subprocess.SubprocessError, OSError) as e:  # the monitor may be off for a moment
                    print(f"r4u watch: {e}", file=sys.stderr)
                    failed += 1
                else:
                    texts, wait = news.look(paras, time.monotonic())
                    if texts:
                        request("say", text="\n\n".join(texts), queue=wait)
            # a moving picture is recognised again each time: rest twice as long as that took
            time.sleep(max(EVERY, 2 * (time.monotonic() - began)))
    finally:
        pidfile.unlink(missing_ok=True)
        for f in Path(shot).parent.glob(Path(shot).name + "*"):
            f.unlink(missing_ok=True)


def main(args: list[str]):
    from . import look
    from .cli import request
    if args[:1] == ["--at"]:
        return run([int(n) for n in args[1:5]])
    if pid := look._running(state_file().with_name("watch.pid")):
        os.kill(pid, signal.SIGTERM)
        request("say", text="Auto read is off.")
        return
    look.main(["--watch"])
