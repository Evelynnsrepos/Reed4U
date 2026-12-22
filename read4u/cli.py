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
  r4u next | back       skip a sentence, or hear the last one again (media keys work too)
  r4u speed [1.5 | + | -]                    reading speed, 0.5 to 4
  r4u look              hover to read: a glass box follows the text under the pointer, click reads it
                        (shift+click: from there on), Esc closes. Needs grim, tesseract and quickshell
  r4u caption [on|off]  a strip with the sentence being read: show it now, or always (or never) with the hotkey
  r4u follow            what is being read, as a line of JSON each time it changes, until it ends
  r4u tray [--autostart | --no-autostart]   Windows: tray icon and hotkeys (Win+Shift+R selection,
                        Win+Ctrl+Shift+R clipboard); --autostart starts it at login
  r4u use [VOICE] [--studio] [--lang de]   switch the hotkey (or audiobook) voice; no VOICE: list them
  r4u device [auto|gpu|cpu]                 where voices run; cpu keeps the graphics card free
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
  r4u bench FILE|TEXT [--voices a,b] [--out DIR]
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
            if cmd not in ("say", "pause", "resume"):  # nothing to control: don't start it for that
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
    if args[0] in ("device", "theme"):
        from . import themes
        key = args[0]
        choices, now = (config.DEVICES, cfg.get("device", "auto")) if key == "device" else (themes.NAMES, cfg.get("theme", "material"))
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


def speed(value: str | None):
    """`r4u speed 1.5`, or + and - for a key. Kept in config.toml; what is being read changes at once."""
    from . import config, ui
    now = config.speed()
    if value is None:
        print(f"{now:g}")
        return
    try:
        new = round(now + {"+": .1, "-": -.1}[value], 2) if value in ("+", "-") else float(value)
    except ValueError:
        raise SystemExit("r4u: speed is a number from 0.5 to 4, or + or -") from None
    ui.set_reading({"speed": min(max(new, .5), 4.0)})


def follow():
    """The daemon's status each time it changes, until it has been quiet for a second."""
    last, quiet = None, 0
    while quiet < 20:
        st = request("status")
        quiet = 0 if st.get("speaking") else quiet + 1
        if st != last:
            yield st
            last = st
        time.sleep(.05)


def caption():
    """After a hotkey read: show the strip with the current sentence, if it is on and can run here."""
    from . import config, look
    if config.load()["caption"] and look.available():
        subprocess.Popen([sys.executable, "-m", "read4u.cli", "caption"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def _engine(label: str, lang: str = "en"):
    from . import config, engines
    v = config.voice(label, lang=lang)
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
                   (_opt(args, "--voices"), _opt(args, "--out"), _opt(args, "--lang")))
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
    for label in labels:
        engine = None
        gc.collect()  # two studio voices don't fit on one GPU
        try:
            t0 = time.time()
            engine = _engine(label, lang)
            t1 = time.time()
            audio = np.concatenate([engine.synth(s) for s in passage])
            t2 = time.time()
        except (Exception, SystemExit) as e:
            print(f"{label:16} failed: {e}")
            continue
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
    if cmd in ("use", "device", "theme"):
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
    if cmd == "caption":
        from . import look, ui
        if args[1:] in (["on"], ["off"]):
            ui.set_reading({"caption": args[1] == "on"})
        else:
            look.caption()
        return
    if cmd == "follow":
        for st in follow():
            print(json.dumps(st, ensure_ascii=False), flush=True)
        return
    if cmd == "extract":
        return extract(args[1:])
    if cmd == "speed":
        return speed(args[1] if len(args) > 1 else None)
    if cmd in ("stop", "pause", "resume", "quit", "next", "back"):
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
        reply = request("say", text=sources.read_file(cmd, pages), title=Path(cmd).stem)
    else:
        reply = request("say", text=" ".join(args))
    if cmd in ("sel", "clip") and reply.get("sentences"):
        caption()
    if not reply.get("ok"):
        raise SystemExit("r4u: " + reply.get("error", "failed"))


if __name__ == "__main__":
    main()
