"""r4u: the one command shells, hotkeys and apps call."""
import json
import os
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
  r4u look              hover to read: a glass box follows the text under the pointer, click reads it
                        (shift+click: from there on), Esc closes. Needs grim, tesseract and quickshell
  r4u tray [--autostart | --no-autostart]   Windows: tray icon and hotkeys (Win+Shift+R selection,
                        Win+Ctrl+Shift+R clipboard); --autostart starts it at login
  r4u use [VOICE] [--studio] [--lang de]   switch the hotkey (or audiobook) voice; no VOICE: list them
  r4u device [auto|gpu|cpu]                 where voices run; cpu keeps the graphics card free
  r4u quality [auto|best|balanced|fast]     how much time voices may take; auto: hotkey balanced, audiobooks best
  r4u threads [N]       processor threads for the voices; 0: automatic
  r4u theme [material|marathon|custom|follow-mrthn|follow-noctalia]   the look of the window and the glass
  r4u info              what is set up, as JSON (version, voices, engines, device), for apps
  r4u --app NAME ...    any command with that app's own settings and voices (or READ4U_APP=NAME)
  r4u setup             clone your voice and choose who reads what (opens in a window of its own)
  r4u synth --info      sample rate of raw output (for apps like Tympanicz)
  r4u synth --raw       sentences on stdin, one per line -> 16-bit mono PCM on stdout
                        add --studio for the audiobook voice, or --voice LABEL; --lang de for German
  r4u synth ... --title "Chapter 3"  read as an audiobook chapter: lead-in, title, pause, text, tail
  r4u synth --raw --wav  same, with a WAV header first (sample rate included); detects the language
                        from all of stdin unless --lang is given
  r4u extract BOOK.pdf  chapters (from the PDF outline) as JSON sentences, for audiobook makers
  r4u bench FILE|TEXT [--voices a,b] [--quality best,fast] [--out DIR]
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


def use(args: list[str]):
    """Switch voices or the device in the moment: `r4u use VOICE [--studio] [--lang de]`, `r4u device gpu`.
    Without a value it lists the choices and marks the current one."""
    from . import config, ui
    cfg, lang = config.load(), _opt(args, "--lang", "en")
    rest = [a for a in args[1:] if not a.startswith("--") and a != _opt(args, "--lang")]
    if args[0] == "threads":
        if not rest:
            print(cfg.get("threads", 0))
            return
        req = {"threads": int(rest[0]) if rest[0].isdecimal() else -1}  # -1: refused with the reason
    elif args[0] in ("device", "theme", "quality"):
        from . import themes
        key = args[0]
        choices = {"device": config.DEVICES, "theme": themes.NAMES, "quality": config.QUALITIES}[key]
        now = cfg.get(key, "material" if key == "theme" else "auto")
        if not rest:
            print("\n".join(("* " if d == now else "  ") + d for d in choices))
            return
        req = {key: rest[0]}
    else:
        profile = "studio" if "--studio" in args else "live"
        if not rest:
            now = config.label(profile, cfg, lang)
            choices = list(cfg["voices"]) + (ui.state()["builtin"] if lang == "en" else [])
            print("\n".join(("* " if v == now else "  ") + v for v in choices))
            return
        req = {"profiles": {lang: {profile: rest[0]}}}
    try:
        ui.set_profiles(req)  # validates, writes config.toml and restarts the daemon with it
    except ValueError as e:
        raise SystemExit(f"r4u: {e}")


def _engine(label: str, lang: str = "en", quality: str | None = None):
    from . import config, engines
    v = config.voice(label, config.load() | {"quality": quality} if quality else None, lang)
    return engines.load(v.pop("engine"), **v)


# Chapter timing (seconds), within the 0.5-1 s head and 1-5 s tail audiobook platforms ask for.
LEAD_IN, AFTER_TITLE, TAIL = 0.75, 1.6, 2.0


def synth(args: list[str]):
    from .textprep import language, script
    lang = _opt(args, "--lang")
    if "--info" not in args:
        text = sys.stdin.read()  # whole chapter: paragraphs (blank lines) set the pauses
        if not lang and "--wav" in args:  # the header carries the rate, so detecting is safe
            lang = language(text)
    # else explicit, not detected: --info must report the rate --raw will use
    lang = lang or "en"
    engine = _engine(_opt(args, "--voice") or ("studio" if "--studio" in args else "live"), lang)
    if "--info" in args:
        print(engine.rate)
        return
    import numpy as np
    out = sys.stdout.buffer
    r = engine.rate
    if "--wav" in args:  # WAV header first so the reader learns the rate; sizes unknown while streaming
        import struct
        out.write(b"RIFF" + struct.pack("<I", 0xFFFFFFFF) + b"WAVEfmt " +
                  struct.pack("<IHHIIHH", 16, 1, 1, r, r * 2, 2, 16) + b"data" + struct.pack("<I", 0xFFFFFFFF))

    def say(s, pause):
        pcm = np.clip(engine.synth(s), -1, 1) if s else np.zeros(0)
        out.write((pcm * 32767).astype("<i2").tobytes() + bytes(2 * int(pause * r)))
        out.flush()

    lines = script(text, lang)
    title = _opt(args, "--title")
    if title:  # a chapter, read like an audiobook: lead-in, title, a breath, the text, a longer tail
        if lines and re.sub(r"\W", "", lines[0][0]).lower() == re.sub(r"\W", "", title).lower():
            lines = lines[1:]  # the chapter text starts with its own title already
        say("", LEAD_IN)
        if not re.fullmatch(r"Start|Pages \d+-\d+", title):  # names extract made up, not the book's
            say(title, AFTER_TITLE)
    for s, pause in lines:
        say(s, pause)
    if title:
        say("", TAIL)


def _with_paragraphs(text: str, lang: str) -> list[str]:
    """Sentences with "" after each paragraph: joined by newlines that is a blank line, which synth
    turns back into a paragraph pause."""
    from .textprep import PARAGRAPH, script
    out = []
    for s, pause in script(text, lang):
        out += [s, ""] if pause >= PARAGRAPH else [s]
    return out[:-1] if out and out[-1] == "" else out


def extract(args: list[str]):
    """Book -> JSON chapters of clean sentences, for apps (Tympanicz) that turn it into an audiobook."""
    from .textprep import language, sentences
    path = next(a for a in args if not a.startswith("--"))
    if path.lower().endswith(".pdf"):
        title, chapters = sources.pdf_chapters(path)
    else:
        title, chapters = Path(path).stem, [{"title": Path(path).stem, "text": sources.read_file(path)}]
    lang = _opt(args, "--lang") or language(" ".join(c["text"][:2000] for c in chapters[:5]))
    json.dump({"title": title, "lang": lang,
               "chapters": [{"title": c["title"], "sentences": _with_paragraphs(c["text"], lang)} for c in chapters]},
              sys.stdout, ensure_ascii=False)


def bench(args: list[str]):
    """Same passage, every voice: WAVs plus how long each took (RTF < 1 = faster than real time)."""
    import gc
    import numpy as np
    from . import config, engines
    from .textprep import language, sentences
    src = " ".join(a for a in args if not a.startswith("--") and a not in
                   (_opt(args, "--voices"), _opt(args, "--out"), _opt(args, "--lang"), _opt(args, "--quality")))
    text = sources.read_file(src) if os.path.isfile(src) else src or (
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
    qualities = _opt(args, "--quality", "").split(",")
    if set(qualities) - {"", *config.QUALITIES}:
        raise SystemExit(f"r4u: quality is one of {', '.join(config.QUALITIES)}")
    for label, quality in ((v, q) for v in labels for q in qualities):
        engine = None
        gc.collect()  # two studio voices don't fit on one GPU
        try:
            t0 = time.time()
            engine = _engine(label, lang, quality)
            t1 = time.time()
            audio = np.concatenate([engine.synth(s) for s in passage])
            t2 = time.time()
        except (Exception, SystemExit) as e:
            print(f"{label:16} failed: {e}")
            continue
        label = f"{label} {quality}".strip()
        name = re.sub(r"[^\w.-]+", "_", label)[:60]
        (out / f"{name}.wav").write_bytes(engines.wav_bytes(audio, engine.rate))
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
    if "--app" in args:  # an app's own settings and daemon (see config.app)
        i = args.index("--app")
        os.environ["READ4U_APP"] = args[i + 1]
        del args[i:i + 2]
    cmd = args[0] if args else None
    if sys.platform == "win32" and sys.stdin:  # pipes default to the ANSI code page there; shells and apps send UTF-8
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")

    if cmd in ("-h", "--help", "help") or (cmd is None and sys.stdin.isatty()):
        print(USAGE)
        return
    if cmd == "synth":
        return synth(args[1:])
    if cmd in ("use", "device", "theme", "quality", "threads"):
        return use(args)
    if cmd == "info":  # for apps that connect to Read4U: what is set up, as JSON
        from . import __version__, ui
        st = {k: v for k, v in ui.state().items() if k != "passages"}
        print(json.dumps({"version": __version__, **st, "running": state_file().exists()}, ensure_ascii=False))
        return
    if cmd == "setup":
        from . import ui
        return ui.main()
    if cmd == "bench":
        return bench(args[1:])
    if cmd == "tray":
        from . import win
        return win.tray(args[1:])
    if cmd == "look":
        from . import look
        return look.main(args[1:])
    if cmd == "extract":
        return extract(args[1:])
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
    elif len(args) == 1 and os.path.isfile(cmd):  # not Path.is_file(): long text raises there
        reply = request("say", text=sources.read_file(cmd, pages))
    else:
        reply = request("say", text=" ".join(args))
    if not reply.get("ok"):
        raise SystemExit("r4u: " + reply.get("error", "failed"))


if __name__ == "__main__":
    main()
