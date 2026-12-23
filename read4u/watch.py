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

GRACE = 3  # seconds a text may be gone (a cursor over it, a misread) without being read again
EVERY = .4  # seconds between two looks
END = tuple(".!?…。！？\"”")


def _plain(text: str) -> str:
    return "".join(c for c in text.lower() if c.isalnum())


def _same(a: str, b: str) -> bool:
    """The same text, give or take a few misread letters."""
    return SequenceMatcher(None, _plain(a), _plain(b), autojunk=False).ratio() > .85


def _goes_on(heard: str, text: str) -> str:
    """What came after the part that was heard: games type their text out letter by letter."""
    n, words = len(heard.split()), text.split()
    return " ".join(words[n:]) if len(words) >= n + 2 and _same(heard, " ".join(words[:n])) else ""


def _scrap(text: str) -> bool:
    """Patterns in the picture come out as a few letters or one small word; "No." is a real answer."""
    words = text.split()
    return text.isascii() and text[-1] not in END and (max(len(_plain(w)) for w in words) < 3 or len(words) == 1 and text.islower())


def _overlap(p: dict, q: dict) -> bool:
    return (p["x"] < q["x"] + q["w"] and q["x"] < p["x"] + p["w"]
            and p["y"] < q["y"] + q["h"] and q["y"] < p["y"] + p["h"])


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
        for p in paras:
            text = p["text"]
            part = next((h for h in self.heard if _goes_on(h["text"], text)), None)
            known = part or next((h for h in self.heard if _same(h["text"], text)), None)
            if known:
                known["seen"] = now
            if known and not part:
                continue
            if still[text] < (2 if text[-1] in END else 3):
                continue
            out.append((_goes_on(part["text"], text) if part else text, {**p, "seen": now}))
            if part:
                self.heard.remove(part)
        if out:
            self.said = [p for _, p in out]
        # what was heard may be read again once something else was read in its place, or after a while; labels like
        # a name or "Skip" come back with every line, so for them only the first counts
        self.heard = [h for h in self.heard if h["seen"] == now or (now - h["seen"] < GRACE or len(h["text"].split()) < 3 and len(h["text"]) < 25)
                      and not any(_overlap(h, p) for _, p in out)] + [p for _, p in out]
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
