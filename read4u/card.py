"""One big voice at a time on the graphics card: on most of them a second one doesn't fit, and then the driver takes
the program down. Every Read4U process that loads a big voice holds one lock as long as it has it. Whoever waits says so;
books then step aside for a voice someone wants to hear now, and an idle voice for a book."""
import sys
import threading
import time
from pathlib import Path

BIG = ("voxcpm", "qwen", "chatterbox")
ROOM = 20 << 30  # bytes; a card with this much holds two of them
PATIENCE = 180  # seconds; a book finishes its sentence first

_guard = threading.Lock()
_held = None


def _file(name: str) -> Path:  # one for all apps' setups
    from .daemon import state_file
    path = state_file(shared=True).with_name(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def grab(f) -> bool:
    """Lock an open file, unless another process has it. The lock ends with the file or the process, also in a crash."""
    try:
        if sys.platform == "win32":
            import msvcrt
            at = f.tell()
            f.seek(1 << 30)  # Windows keeps others from reading what is locked, so lock a place behind the end
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            finally:
                f.seek(at)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def needs(engine: str, device: str = "auto") -> bool:
    """Does this voice need the card for itself?"""
    if engine not in BIG or device == "cpu":
        return False
    import torch
    return torch.cuda.is_available() and torch.cuda.get_device_properties(0).total_memory < ROOM


def held() -> bool:
    return _held is not None


def wanted(who: str) -> bool:
    """Is another program waiting for the card, for "live" reading or for a "book"?"""
    try:
        return time.time() - _file(f"card-wanted-{who}").stat().st_mtime < 3
    except OSError:
        return False


def take(who: str = "live") -> bool:
    """Try once. If it is taken, whoever has it learns that `who` is waiting, as long as this is called again and again."""
    global _held
    with _guard:
        if _held:
            return True
        if who == "live" or not wanted("live"):
            f = open(_file("card-lock"), "ab")
            if grab(f):
                _held = f
                return True
            f.close()
    _file(f"card-wanted-{who}").touch()
    return False


def wait():
    """For a voice someone wants to hear now."""
    end = time.monotonic() + PATIENCE
    while not take():
        if time.monotonic() > end:
            raise RuntimeError("Another voice is using the graphics card. Stop what is being read, then try again.")
        time.sleep(.2)


def leave():
    global _held
    with _guard:
        if _held:
            _held.close()
            _held = None


def lend(lock, busy, drop):
    """Runs next to a program that keeps its voice loaded, and gives the card to whoever waits for it: at once to a voice
    for reading, after half a minute of quiet to a book. `lock`: held while the voice loads or speaks. `drop`: forget the voice."""
    # shortcut: a reading that is paused keeps the card, and a book waits; drop the voice then too if that annoys someone
    from . import engines
    last = time.monotonic()
    while True:
        time.sleep(.5)
        if busy() or lock.locked():
            last = time.monotonic()
        elif held() and (wanted("live") or wanted("book") and time.monotonic() - last > 30) and lock.acquire(blocking=False):
            try:
                if not busy():
                    drop()
                    engines.free()
            finally:
                lock.release()
