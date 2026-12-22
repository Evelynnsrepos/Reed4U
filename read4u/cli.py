"""r4u: the one command shells, hotkeys and apps call."""
import json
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
  r4u synth --raw       sentences on stdin, one per line -> 16-bit mono PCM on stdout"""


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


def synth(args: list[str]):
    from . import engines
    from .textprep import sentences
    engine = engines.load()
    if "--info" in args:
        print(engine.rate)
        return
    import numpy as np
    out = sys.stdout.buffer
    for line in sys.stdin:
        for s in sentences(line):
            pcm = np.clip(engine.synth(s), -1, 1)
            out.write((pcm * 32767).astype("<i2").tobytes())
            out.flush()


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
