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
  r4u FILE|URL [--pages 3-10] [--start]      read a PDF, EPUB, Word, HTML or text file, or a web page;
                        goes on where you stopped, --start reads from the beginning
  r4u comic FILE        read a comic or manga bubble by bubble, with moods and sound effects: CBZ, CBR, PDF, a picture
                        or a folder of pictures
  r4u comic             the same for the comic on the screen (needs what `r4u look` needs)
  r4u add FILE|URL|TEXT|sel|clip             read this after what is being read now
  r4u queue [next | clear]                   what comes after it; go on with the next one; empty it
  r4u save FILE|URL|TEXT OUT.mp3 [--voice LABEL | --preset fast] [--lang de] [--force]
                        save as audio with the audiobook voice (mp3, ogg, opus, flac, wav); after Ctrl+C or
                        a power cut, the same command goes on where it stopped
  r4u books [pause | resume]                 pause everything that makes books, also for apps, and free the graphics card
  r4u preset            the ways to make books: "best", "fast" and your own
  r4u preset NAME [--voice LABEL [--lang de]] [--quality fast] | NAME --remove   make, change or forget one
  r4u sel               read the highlighted text, or stop if already reading (hotkey)
  r4u clip              same for the clipboard
  r4u stop | pause | resume | status | quit
  r4u next | back       skip a sentence, or hear the last one again (media keys work too)
  r4u speed [1.5 | + | -]                    reading speed, 0.5 to 4
  r4u sleep [30 | end | off]                 stop after so many minutes, or at the end of the chapter; resume goes on
  r4u pronounce [WORD [SPOKEN | --remove]]   say a word your way: r4u pronounce niri neary; no WORD: list them
  r4u orca [on | off]   Linux: offer Read4U's voices to Orca and other screen readers (Speech Dispatcher)
  r4u look              hover to read: a glass box follows the text under the pointer, click reads it
                        (shift+click: from there on), dragging draws a box to read, Esc closes.
                        Needs grim, tesseract and quickshell
  r4u box               draw a box on the screen, like a screenshot of an area, and hear the text in it
  r4u watch             auto read for games: draw a box where the text appears, and every new text in it is read
                        while you play on; again: off
  r4u caption [on|off]  a strip with the sentence being read: show it now, or always (or never) with the hotkey
  r4u follow            what is being read, as a line of JSON each time it changes, until it ends
  r4u tray [--autostart | --no-autostart]   Windows: tray icon and hotkeys (Win+Shift+R selection,
                        Win+Ctrl+Shift+R clipboard); --autostart starts it at login
  r4u use [VOICE] [--studio] [--lang de]   switch the hotkey (or audiobook) voice; no VOICE: list them
  r4u device [auto|gpu|cpu]                 where voices run; cpu keeps the graphics card free
  r4u quality [auto|best|balanced|fast]     how much time voices may take; auto: hotkey balanced, audiobooks best
  r4u threads [N]       processor threads for the voices; 0: automatic
  r4u gpu [N]           percent of the graphics card that books may use, 10 to 100; 50 keeps the PC usable meanwhile
  r4u theme [system|material|marathon|custom|follow-mrthn|follow-noctalia]   the look of the window and the glass
  r4u info              what is set up, as JSON (version, voices, engines, device), for apps
  r4u --app NAME ...    any command with that app's own settings and voices (or READ4U_APP=NAME)
  r4u setup [FILE]      the Read4U window: listen, clone your voice, settings; FILE is read right away
  r4u voices            the same window, open where you hear every voice and choose the one that reads to you
  r4u synth --info      sample rate of raw output (for apps like Tympanicz)
  r4u synth --raw       sentences on stdin, one per line -> 16-bit mono PCM on stdout
                        add --studio for the audiobook voice, --voice LABEL or --preset NAME; --lang de for German
  r4u synth ... --title "Chapter 3"  read as an audiobook chapter: lead-in, title, pause, text, tail
  r4u synth --raw --wav  same, with a WAV header first (sample rate included); detects the language
                        from all of stdin unless --lang is given; the same text again after a stop goes on there
  r4u synth ... --timing  stderr also says when each sentence starts, one line of JSON each
  r4u extract BOOK      chapters (PDF, EPUB, Word...) as JSON sentences, for audiobook makers;
                        --cover adds a PDF's author and cover
  r4u bench FILE|TEXT [--voices a,b] [--quality best,fast] [--out DIR]
                        voices: labels from config.toml, or "kokoro:bf_emma", "voxcpm:a calm narrator"
                        (use ; between voices when a description contains commas)
                        read the same passage with every voice in your config, save WAVs to compare"""


def request(cmd: str, **kw) -> dict:
    for attempt in range(50):
        try:
            st = json.loads(state_file().read_text())
            with socket.create_connection(("127.0.0.1", st["port"]), timeout=5) as s:
                s.settimeout(60)  # a whole book takes the daemon a moment to split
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
                     # a terminal shows the daemon's messages, else they go to its log; an app's pipe closes with this
                     # command, and writing to it fails
                     stderr=None if sys.stderr and sys.stderr.isatty() else subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, **flags)  # DETACHED_PROCESS | NEW_PROCESS_GROUP


def toggle(text_fn, show=lambda text: None) -> dict:
    """show: called with the text before the voice (and perhaps the daemon) has to start, which takes a while."""
    if request("status").get("speaking"):
        return request("stop")
    text = text_fn()
    show(text)
    return request("say", text=text)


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
        now = cfg.get(key, "system" if key == "theme" else "auto")
        if not rest:
            print("\n".join(("* " if d == now else "  ") + d for d in choices))
            return
        req = {key: rest[0]}
    else:
        profile = "studio" if "--studio" in args else "live"
        if not rest:
            now = config.label(profile, cfg, lang)
            choices = list(cfg["voices"]) + ui.presets(lang)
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


def gpu(value: str | None):
    """`r4u gpu 50`. A book that is being made follows from its next sentence on."""
    from . import config, ui
    if value is None:
        print(config.gpu_limit())
        return
    try:
        ui.set_reading({"gpu_limit": int(value) if value.isdecimal() else value})
    except ValueError:
        raise SystemExit("r4u: like this: r4u gpu 50 (percent of the graphics card, 10 to 100)") from None


def books(what: str | None):
    from . import unfinished
    if what is None:
        print("paused" if unfinished.paused() else "not paused")
    elif what in ("pause", "resume"):
        unfinished.pause(what == "pause")
    elif what == "list":
        for b in unfinished.making():
            left = f", about {unfinished.duration(b['left'])} left" if b["left"] else ""
            print(f"{b['title'] or 'A book'}: {b['done']} of {b['total']} sentences" + (", waiting" if b["waiting"] else left))
    else:
        raise SystemExit("r4u: r4u books, r4u books list, r4u books pause or r4u books resume")


def preset(args: list[str]):
    from . import config, ui
    if not args:
        for name, p in config.books().items():
            print(f"{name}: " + ", ".join(f"{lang} {config.book(name, lang)[0]}" for lang in ("en", "de")) + f", quality {p.get('quality', 'auto')}")
        return
    voice = _opt(args, "--voice")
    req = {"name": args[0], "remove": "--remove" in args, "quality": _opt(args, "--quality"),
           "voices": {_opt(args, "--lang", "en"): voice} if voice else {}}
    if not (req["remove"] or req["quality"] or voice):
        raise SystemExit("r4u: like this: r4u preset quick --voice kokoro:af_heart --quality fast")
    try:
        ui.set_preset(req)
    except ValueError as e:
        raise SystemExit(f"r4u: {e}") from None


def pronounce(args: list[str]):
    from . import config, ui
    if not args:
        print("\n".join(f"{word}: {spoken}" for word, spoken in config.sayings().items()) or "no words yet")
        return
    word, spoken = args[0], " ".join(a for a in args[1:] if a != "--remove")
    if len(args) == 1:
        print(config.sayings().get(word, "read as it is"))
        return
    try:
        ui.set_saying({"word": word, "spoken": spoken})
    except ValueError as e:
        raise SystemExit(f"r4u: {e}")


def sleep(value: str | None):
    if value is None:
        left = request("status").get("sleep")
        print("no sleep timer" if left is None else "at the end of the chapter" if left == "end" else f"in {left} min")
        return
    if value not in ("end", "off") and not (value.isdigit() and 1 <= int(value) <= 1440):
        raise SystemExit("r4u: like this: r4u sleep 30 (minutes), r4u sleep end or r4u sleep off")
    if request("sleep", after=value).get("down"):
        raise SystemExit("r4u: nothing is being read")


def follow(wait=False):
    """The daemon's status each time it changes, until it has been quiet for a second.
    wait: the reading was only just asked for, so give it 10 seconds to begin (the daemon may have to start)."""
    last, quiet, limit = None, 0, 200 if wait else 20
    while quiet < limit:
        st = request("status")
        quiet = 0 if st.get("speaking") else quiet + 1
        if st.get("speaking") or st["current"]:  # it began, or failed: then `current` is the error
            limit = 20
        if st != last:
            yield st
            last = st
        time.sleep(.05)


def caption(text: str, nothing: str):
    """A hotkey was pressed: show at once that Read4U is getting ready, or that there is nothing to read. Then the
    strip shows the current sentence, if that is on."""
    from . import config, look
    from .textprep import sentences
    if look.available():
        note = [] if sentences(text, skip=config.skip()) else [nothing]
        subprocess.Popen([sys.executable, "-m", "read4u.cli", "caption", "--wait", *note], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def _engine(label: str, lang: str = "en", quality: str | None = None):
    from . import config, engines
    v = config.voice(label, lang=lang, quality=quality)
    return engines.load(v.pop("engine"), **v)


# Chapter timing (seconds), within the 0.5-1 s head and 1-5 s tail audiobook platforms ask for.
LEAD_IN, AFTER_TITLE, TAIL = 0.75, 1.6, 2.0


def synth(args: list[str]):
    from .textprep import language
    lang = _opt(args, "--lang")
    if "--info" not in args:
        text = sys.stdin.read()  # whole chapter: paragraphs (blank lines) set the pauses
        if not lang and "--wav" in args:  # the header carries the rate, so detecting is safe
            lang = language(text)
    # else explicit, not detected: --info must report the rate --raw will use
    lang = lang or "en"
    from . import card, config, engines, unfinished
    label, quality = _opt(args, "--voice") or ("studio" if "--studio" in args else "live"), None
    if "--preset" in args:
        label, quality = config.book(_opt(args, "--preset"), lang)
    if "--info" in args:
        print(_engine(label, lang, quality).rate)
        return
    lines = narration([{"title": _opt(args, "--title") or "", "text": text}], lang)
    voice = config.voice(label, lang=lang, quality=quality)
    book = unfinished.Book.of(voice, lines)
    book.title = _opt(args, "--title") or ""

    def load():
        if label != "live":
            book.wait(big=card.needs(voice["engine"], voice.get("device", "auto")))
        return _engine(label, lang, quality)
    engine = load()
    out = sys.stdout.buffer
    r = engine.rate
    if "--wav" in args:  # WAV header first so the reader learns the rate; sizes unknown while streaming
        import struct
        out.write(b"RIFF" + struct.pack("<I", 0xFFFFFFFF) + b"WAVEfmt " +
                  struct.pack("<IHHIIHH", 16, 1, 1, r, r * 2, 2, 16) + b"data" + struct.pack("<I", 0xFFFFFFFF))

    timing, at = "--timing" in args, 0  # samples written so far
    for i, (s, pause) in enumerate(lines):
        if label != "live" and unfinished.held_up():
            engine = None
            engines.free()
            engine = load()
        if s and timing:  # on a line of its own, whatever a voice's progress bar left behind
            print("\n" + json.dumps({"at": round(at / r, 3), "text": s, "i": i, "n": len(lines), "left": book.left(i)}), file=sys.stderr, flush=True)
        pcm = book.say(engine, i, s, 100 if label == "live" else config.gpu_limit())
        data = (pcm * 32767).astype("<i2").tobytes() + bytes(2 * int((engines.pause(engine, pause) if s else pause) * r))
        at += len(data) // 2
        out.write(data)
        out.flush()
    book.forget()


def narration(chapters: list[dict], lang: str) -> list[tuple[str, float]]:
    """(sentence, pause after it) the way an audiobook goes. A chapter with a title gets a lead-in, the title,
    a breath, the text and a longer tail; an empty sentence is just the pause."""
    from . import config
    from .digits import spoken
    from .textprep import chapter
    out, sayings = [], config.sayings()
    for c in chapters:
        name, lines = chapter(c["title"], c["text"], lang, config.skip())
        if c["title"]:
            out += [("", LEAD_IN)] + ([(name, AFTER_TITLE)] if name else []) + lines + [("", TAIL)]
        else:
            out += lines
    return [(spoken(s, lang, sayings), pause) for s, pause in out]


FORMATS = {".mp3": ("MP3", None), ".ogg": ("OGG", "VORBIS"), ".opus": ("OGG", "OPUS"), ".flac": ("FLAC", None), ".wav": ("WAV", None)}


def one_file(chapters: list[dict], lang: str) -> list[tuple[str, float]]:
    """narration() for a single audio file: no breaks where `sources` only cut a PDF into parts."""
    from .textprep import MADE_UP
    return narration([{**c, "title": "" if MADE_UP.fullmatch(c["title"]) else c["title"]} for c in chapters], lang)


def save_audio(engine, title: str, lines: list[tuple[str, float]], out: Path, book, progress=lambda done, total: None):
    """Written next to `out` first, so a half-finished file never looks like a whole one. What `book` (see
    unfinished.py) has already is not spoken again."""
    import numpy as np
    import soundfile
    from . import config
    from .engines import pause as own_pause
    from .unfinished import flush
    kind, subtype = FORMATS[out.suffix.lower()]
    tmp = out.with_name(f".{out.name}.part")
    try:
        with soundfile.SoundFile(str(tmp), "w", engine.rate, 1, subtype=subtype, format=kind) as f:
            if title:
                f.title = title
            for i, (s, pause) in enumerate(lines):
                progress(i, len(lines))
                if s:
                    f.write(book.say(engine, i, s, config.gpu_limit()))
                    pause = own_pause(engine, pause)
                f.write(np.zeros(int(pause * engine.rate), np.float32))
        with open(tmp, "rb+") as f:
            flush(f)  # before its sentences go
        os.replace(tmp, out)
        book.forget()
    finally:
        tmp.unlink(missing_ok=True)


def save(args: list[str]):
    from . import card, config, engines, unfinished
    from .textprep import language
    rest = [a for i, a in enumerate(args) if not a.startswith("--") and (not i or args[i - 1] not in ("--voice", "--lang", "--preset"))]
    if len(rest) != 2 or Path(rest[1]).suffix.lower() not in FORMATS:
        raise SystemExit("r4u: like this: r4u save notes.pdf notes.mp3 (or .ogg, .opus, .flac, .wav)")
    out = Path(rest[1]).expanduser()
    if out.exists() and "--force" not in args:
        raise SystemExit(f"r4u: {out} is already there; add --force to replace it")
    what = source(rest[0])
    chapters = what.get("chapters") or [{"title": "", "text": what["text"]}]
    lang = _opt(args, "--lang") or language("\n".join(c["text"][:4000] for c in chapters[:5]))
    lines = one_file(chapters, lang)
    if not lines:
        raise SystemExit("r4u: there is nothing to read in that")

    def progress(done, total):
        if unfinished.held_up():
            raise unfinished.Paused
        print(f"\rr4u: sentence {done + 1} of {total}", end="", file=sys.stderr, flush=True)
    label, quality, title = _opt(args, "--voice") or "studio", None, what.get("title", "")
    if "--preset" in args:
        label, quality = config.book(_opt(args, "--preset"), lang)
    voice = config.voice(label, lang=lang, quality=quality)
    book = unfinished.Book.of(voice, lines, title=title or lines[0][0][:40], tag=title, lang=lang,
                              label=config.label(label, config.load(), lang), quality=quality, path=str(out.absolute()))
    if done := book.done():
        print(f"Going on: {done} sentences are done already", file=sys.stderr)
    try:
        while True:
            if unfinished.paused():
                print("\rr4u: books are paused; r4u books resume goes on", file=sys.stderr)
            engines.free()
            book.wait(big=card.needs(voice["engine"], voice.get("device", "auto")))
            try:
                save_audio(_engine(label, lang, quality), title, lines, out, book, progress)
                break
            except unfinished.Paused:
                pass
    except KeyboardInterrupt:
        raise SystemExit("\nr4u: stopped. The same command goes on from here.")
    print(f"\rSaved {out}" + " " * 20, file=sys.stderr)


def _comic(args: list[str]) -> str | None:
    """The comic in `r4u comic FILE`, `r4u FILE.cbz` or `r4u add FILE.cbz`."""
    from .comic import is_comic
    if args[0] == "comic" and len(args) == 2:
        return args[1]
    what = args[-1]
    return what if len(args) == 1 + (args[0] == "add") and len(what) < 4000 and is_comic(what) and os.path.isfile(what) else None


def source(what: str, pages: str | None = None) -> dict:
    """What a person points at, as the fields of a `say` request: a file, a web address, sel, clip or plain text."""
    from .documents import URL
    if what in ("sel", "clip"):
        return {"text": sources.selection(primary=what == "sel")}
    if URL.fullmatch(what) or os.path.isfile(what):  # not Path.is_file(): long text raises there
        title, chapters = sources.book(what, pages)
        key = what if URL.fullmatch(what) else str(Path(what).resolve())
        return {"chapters": chapters, "title": title, "key": key + (f"#{pages}" if pages else "")}
    return {"text": what}


def _with_paragraphs(text: str, lang: str, skip=()) -> list[str]:
    """Sentences with "" after each paragraph: joined by newlines that is a blank line, which synth
    turns back into a paragraph pause."""
    from .textprep import PARAGRAPH, script
    out = []
    for s, pause in script(text, lang, skip):
        out += [s, ""] if pause >= PARAGRAPH else [s]
    return out[:-1] if out and out[-1] == "" else out


def extract(args: list[str]):
    """Book -> JSON chapters of clean sentences, for apps (Tympanicz) that turn it into an audiobook."""
    from . import config
    from .textprep import language
    path = next(a for a in args if not a.startswith("--"))
    title, chapters = sources.book(path)
    chapters = [{**c, "title": c["title"] or title} for c in chapters]
    lang = _opt(args, "--lang") or language(" ".join(c["text"][:2000] for c in chapters[:5]))
    more = {}
    if "--cover" in args and path.lower().endswith(".pdf"):
        import base64
        author, cover = sources.pdf_cover(path)
        more = {"author": author, "cover": base64.b64encode(cover).decode()}
    json.dump({"title": title, "lang": lang, **more,
               "chapters": [{"title": c["title"], "sentences": _with_paragraphs(c["text"], lang, config.skip())} for c in chapters]},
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
        return ui.main(args[1:])
    if cmd == "voices" and len(args) == 1:
        from . import ui
        return ui.main(view="voices")
    if cmd == "bench":
        return bench(args[1:])
    if cmd == "tray":
        from . import win
        return win.tray(args[1:])
    if cmd in ("look", "box"):
        from . import look
        return look.main(["--box"] if cmd == "box" else args[1:])
    if args == ["comic"]:
        from . import look
        return look.main(["--comic"])
    if cmd == "watch":
        from . import watch
        return watch.main(args[1:])
    if cmd == "caption":
        from . import look, ui
        if args[1:] in (["on"], ["off"]):
            ui.set_reading({"caption": args[1] == "on"})
        else:
            look.caption(args[1:])
        return
    if cmd == "follow":
        for st in follow("--wait" in args):
            print(json.dumps(st, ensure_ascii=False), flush=True)
        return
    if cmd == "extract":
        return extract(args[1:])
    start_over = "--start" in args
    if start_over:
        args.remove("--start")
        cmd = args[0] if args else None
    if cmd == "save":
        return save(args[1:])
    if cmd == "queue":
        if args[1:] not in ([], ["next"], ["clear"]):
            raise SystemExit("r4u: r4u queue, r4u queue next or r4u queue clear")
        if args[1:]:
            request("queue", what=args[1])
        else:
            st = request("status")
            print("\n".join([f"now: {st['title'] or st['current']}"] * bool(st["speaking"]) + st.get("queue", [])) or "nothing is waiting")
        return
    if cmd == "gpu" and len(args) < 3:
        return gpu(args[1] if args[1:] else None)
    if cmd == "books" and len(args) < 3:
        return books(args[1] if args[1:] else None)
    if cmd == "preset":
        return preset(args[1:])
    if cmd == "pronounce":
        return pronounce(args[1:])
    if cmd == "orca":
        from . import orca
        return orca.main(args[1:])
    if cmd == "sleep":
        return sleep(args[1] if len(args) > 1 else None)
    if cmd == "speed":
        return speed(args[1] if len(args) > 1 else None)
    if cmd in ("stop", "pause", "resume", "quit", "next", "back"):
        reply = request(cmd)
    elif cmd == "status":
        reply = request("status")
        print(("speaking: " if reply.get("speaking") else "") + reply["current"] or "idle")  # not speaking: "error: ..." or empty
    elif cmd == "sel":
        reply = toggle(lambda: sources.selection(primary=True), lambda text: caption(text, "No text is marked"))
    elif cmd == "clip":
        reply = toggle(lambda: sources.selection(primary=False), lambda text: caption(text, "No text is copied"))
    elif cmd is None:
        reply = request("say", text=sys.stdin.read())
    elif comic := _comic(args):
        from .comic import Book, read
        reply = read(Book(comic), str(Path(comic).resolve()), start_over=start_over, queue=cmd == "add", wait=True)
        if reply.get("ok") and not reply["sentences"]:
            raise SystemExit("r4u: found no text in that comic")
    elif cmd == "add" and len(args) > 1:
        reply = request("say", **source(args[1] if len(args) == 2 else " ".join(args[1:]), pages), queue=True)
        if reply.get("queued"):
            print(f"{reply['queued']} waiting")
    else:
        reply = request("say", **source(cmd if len(args) == 1 else " ".join(args), pages), start_over=start_over)
        if reply.get("from"):
            print(f"Going on at sentence {reply['from'] + 1} of {reply['sentences']} (--start reads from the beginning)")
    if not reply.get("ok"):
        raise SystemExit("r4u: " + reply.get("error", "failed"))


if __name__ == "__main__":
    main()
