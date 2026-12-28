"""The Read4U window (the launcher icon, or `r4u setup`): listen, clone voices, choose settings.

The browser records or decodes the clip and sends WAV; this side checks it, saves it next to the
config, edits config.toml (keeping comments) and synthesizes previews. 127.0.0.1 only, and every
/api call needs the random token from the opened address."""
import base64
import io
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import tempfile
import sys
import threading
import time
import traceback
import wave
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
from pathlib import Path

import tomlkit

from . import card, comic, config, engines, look, orca, parts, recordings, themes, unfinished
from .daemon import keep_log
from .textprep import SKIP

PASSAGES = {
    "en": "The old lighthouse keeper climbed the stairs one last time. Below him, the sea was calm, silver under "
          "the moon. He had kept the light burning for forty years, through storms and quiet nights alike, and it "
          "had never once let him down.",
    "de": "Der alte Leuchtturmwärter stieg ein letztes Mal die Treppe hinauf. Unter ihm lag das Meer ruhig und "
          "silbern im Mondlicht. Vierzig Jahre lang hatte er das Licht gehütet, in stürmischen wie in stillen "
          "Nächten, und es hatte ihn nie im Stich gelassen.",
}
KOKORO = ["af_heart", "af_bella", "af_nicole", "af_sarah", "af_aoede", "af_kore", "am_michael", "am_fenrir",
          "am_puck", "bf_emma", "bf_isabella", "bm_george", "bm_fable"]
KOKORO_MORE = {  # Kokoro's voices in the other languages, best first
    "es": ["ef_dora", "em_alex", "em_santa"],
    "fr": ["ff_siwis"],
    "it": ["if_sara", "im_nicola"],
    "pt": ["pf_dora", "pm_alex", "pm_santa"],
    "hi": ["hf_alpha", "hf_beta", "hm_omega", "hm_psi"],
    "ja": ["jf_alpha", "jf_gongitsune", "jf_nezumi", "jf_tebukuro", "jm_kumo"],
    "zh": ["zf_xiaobei", "zf_xiaoni", "zf_xiaoxiao", "zf_xiaoyi", "zm_yunjian", "zm_yunxi", "zm_yunxia", "zm_yunyang"],
}
# Pocket's own voices: each one speaks every language it has. The two under a non-commercial license are left out
POCKET = {"en": ["anna", "caro_davy", "eve", "mary", "charles", "george", "marius", "peter_yearsley", "stuart_bell"],
          "de": ["juergen", "anna", "eve", "charles", "michael"]}
STYLES = {"a calm, warm woman": "Clara", "a bright, friendly young woman": "Mia", "a soft, quiet woman, for falling asleep": "Luna",
          "a deep, calm man telling a story": "Arthur", "an old, kind man, slow and gentle": "Walter"}  # VoxCPM2: description -> name
INTRO = {  # what a voice says about itself; after a change, run scripts/make_samples.py again
    "en": "Hi, I'm {}. This is how I sound when I read to you.", "de": "Hallo, mein Name ist {}. So klinge ich, wenn ich dir vorlese.",
    "es": "Hola, me llamo {}. Así sueno cuando te leo.", "fr": "Bonjour, je m'appelle {}. Voici ma voix quand je te fais la lecture.",
    "it": "Ciao, mi chiamo {}. Ecco come suono quando ti leggo qualcosa.", "pt": "Olá, meu nome é {}. É assim que eu soo quando leio para você.",
    "hi": "नमस्ते, मेरा नाम {} है। मेरी आवाज़ ऐसी है।", "ja": "こんにちは、{}です。私の読み上げる声はこんな感じです。",
    "zh": "你好，我叫{}。我为你朗读的时候，就是这个声音。",
}
LONGER = {"en": " I can read a message, a web page, or a whole book.",  # VoxCPM2 clones the voice from its sample, and 5 seconds are not enough
          "de": " Ich kann eine Nachricht, eine Webseite oder ein ganzes Buch lesen."}
LIVELY = {  # what the livelier clip of a VoxCPM2 voice says (scripts/make_lively.py); it reads with the melody of that clip
    "en": "Oh, you won't believe what happened next! She opened the door, and there he was. Was I scared? Of course I was. But then, very quietly, I started to laugh.",
    "de": "Oh, du glaubst nicht, was dann passiert ist! Sie machte die Tür auf, und da stand er. Hatte ich Angst? Natürlich hatte ich Angst. Aber dann, ganz leise, fing ich an zu lachen.",
}
SPOKEN = {"hf_alpha": "अल्फ़ा", "hf_beta": "बीटा", "hm_omega": "ओमेगा", "hm_psi": "साई",  # names in the script of their language
          "jf_alpha": "アルファ", "jf_gongitsune": "ごんぎつね", "jf_nezumi": "ねずみ", "jf_tebukuro": "てぶくろ", "jm_kumo": "くも",
          "zf_xiaobei": "晓北", "zf_xiaoni": "晓妮", "zf_xiaoxiao": "晓晓", "zf_xiaoyi": "晓伊",
          "zm_yunjian": "云健", "zm_yunxi": "云希", "zm_yunxia": "云夏", "zm_yunyang": "云扬"}
EXTRA = {"ja": "pyopenjtalk", "zh": "pypinyin"}  # languages that need an extra, and a module it brings
LANGS = [*PASSAGES, *KOKORO_MORE]
MODULES = {"voxcpm": "voxcpm", "pocket": "pocket_tts", "chatterbox": "chatterbox", "qwen": "qwen_tts"}  # the engines that clone
MAX_BODY = 280 << 20  # a 200 MB book as base64
IDLE = 300  # seconds without the page's ping before the server quits


def presets(lang: str) -> list[str]:
    """The voices that need no clip and no config entry, of the engines that are installed."""
    return ([f"kokoro:{v}" for v in (KOKORO if lang == "en" else KOKORO_MORE.get(lang, []))]
            + [f"pocket:{v}" for v in POCKET.get(lang, []) if find_spec("pocket_tts")]
            + [f"voxcpm:{v}" for v in STYLES if lang in PASSAGES and find_spec("voxcpm")])


def sample(label: str, lang: str, kind: str = "") -> Path:
    """The recording of a preset that comes with Read4U, so that it plays at once (scripts/make_samples.py)."""
    return Path(__file__).with_name("samples") / lang / (re.sub(r"[^a-z0-9]+", "-", f"{label} {kind}".strip().lower()) + ".mp3")


def intro(label: str, lang: str) -> str:
    """What this voice says when you try it: its own name first."""
    engine, _, voice = label.rpartition(":")
    name = {"kokoro": voice[3:], "pocket": "Jürgen" if voice == "juergen" else voice}.get(engine, voice).replace("_", " ")
    name = SPOKEN.get(voice) or STYLES.get(voice) or (name.title() if engine else name)
    return INTRO[lang].format(name) + (LONGER.get(lang, "") if engine == "voxcpm" else "")


def clips() -> Path:
    return config.path().parent / "voices"


def edit(change):
    """Apply change(doc) to config.toml in one step; comments and unknown keys survive."""
    p = config.path().resolve()  # a symlinked dotfile stays a symlink
    doc = tomlkit.parse(p.read_text(encoding="utf-8")) if p.exists() else tomlkit.document()
    change(doc)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(tomlkit.dumps(doc), encoding="utf-8")
    os.replace(tmp, p)


def _table(doc, key):
    if key not in doc:
        doc[key] = tomlkit.table()
    return doc[key]


def cloners() -> list[str]:
    """The engines that can clone right now. Pocket TTS needs a Hugging Face login for that."""
    def ready(engine):
        if engine != "pocket":
            return True
        from huggingface_hub import get_token
        return bool(get_token())
    return [e for e, module in MODULES.items() if find_spec(module) and ready(e)]


def state() -> dict:
    cfg = config.load()
    return {
        "settings": {k: config.settings(k, cfg) for k in {*cfg["voices"], *(v for lang in LANGS for v in presets(lang))}},
        "voices": [{"label": k, "engine": v.get("engine"),
                    "clone": bool(v.get("ref")) or any(isinstance(x, dict) for x in v.values()),
                    "preset": p if (p := config.preset(k, cfg)) != k else ""}
                   for k, v in cfg["voices"].items()],
        "builtin": presets("en"),
        "presets": {lang: presets(lang) for lang in LANGS},
        "styles": STYLES,
        "profiles": {lang: {p: config.label(p, cfg, lang) for p in ("live", "studio")} for lang in LANGS},
        "more": {lang: {"voices": [f"kokoro:{v}" for v in names], "extra": "" if lang not in EXTRA or find_spec(EXTRA[lang]) else lang}
                 for lang, names in KOKORO_MORE.items()},
        "book_presets": [{"name": k, "quality": p.get("quality", "auto"), "voices": {lang: config.book(k, lang)[0] for lang in LANGS},
                          "own": k in cfg["presets"], "always": k in config.BOOKS} for k, p in config.books(cfg).items()],
        "books_paused": unfinished.paused(),
        "say": config.sayings(cfg),
        "tune": {k: config.tuned(k, cfg) for k in cfg["tune"]} if isinstance(cfg["tune"], dict) else {},
        "engines": [e for e, module in MODULES.items() if find_spec(module)],
        "clone": cloners(),
        "parts": {k: size for k, (_, size) in parts.available().items()},
        "screen": look.available(),
        "orca": None if sys.platform != "linux" or Path("/.flatpak-info").exists() else orca.starter().exists(),
        "passages": PASSAGES,
        "config": str(config.path()),
        "app": config.app(),
        "key": "flatpak run io.github.evelynnsrepos.Read4U sel" if parts.FLATPAK else "r4u sel",
        "theme": themes.resolve(cfg.get("theme")),
        "themes": list(themes.NAMES),
        "device": cfg.get("device", "auto"),
        "speed": config.speed(cfg),
        **{k: cfg[k] for k in READING if k != "speed"},
        "quality": cfg.get("quality", "auto"),
        "threads": cfg.get("threads", 0),
    }


def new_label(name) -> str:
    label = re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")[:40]
    if not label:
        raise ValueError("Give the voice a name with letters or numbers.")
    return label


def add_voice(req: dict) -> dict:
    label = new_label(req["name"])
    engine, lang, text = req["engine"], req["lang"], str(req.get("text", "")).strip()
    if engine not in MODULES or lang not in PASSAGES:
        raise ValueError("Unknown engine or language.")
    if label in config.load()["voices"] or (clips() / f"{label}.wav").exists() or (clips() / label).exists():
        raise ValueError(f"There is already a voice called {label}.")
    if engine == "qwen" and not text:
        raise ValueError("Qwen needs the exact words of the clip.")
    data = base64.b64decode(req["wav"], validate=True)
    try:
        with wave.open(io.BytesIO(data)) as w:
            ok, secs = w.getnchannels() == 1 and w.getsampwidth() == 2, w.getnframes() / w.getframerate()
    except (wave.Error, EOFError, ZeroDivisionError):
        raise ValueError("That is not a readable recording.") from None
    if not ok or not 3 <= secs <= 60:
        raise ValueError("The clip must be 3 to 60 seconds long.")

    voice = {"engine": engine, "ref": str(clips() / f"{label}.wav")}
    if text and engine not in ("chatterbox", "pocket"):
        voice["ref_text"] = text
    if engine == "qwen":
        voice["lang"] = {"en": "English", "de": "German"}[lang]
    if engine == "pocket":
        voice["lang"] = lang
    if engine == "chatterbox" and lang != "en":
        voice.update(variant="multilingual", lang=lang)
    clips().mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(voice["ref"], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(data)
    try:
        edit(lambda doc: _table(doc, "voices").update({label: voice}))
    except Exception:
        Path(voice["ref"]).unlink()
        raise
    return {"label": label}


def connect(req: dict) -> dict:
    """Log in to Hugging Face, which hands out the part of Pocket TTS that clones."""
    from huggingface_hub import login, whoami
    from huggingface_hub.errors import HfHubHTTPError
    key = str(req["key"]).strip()
    if not re.fullmatch(r"hf_\w+", key):
        raise ValueError("This is not the whole key. It starts with hf_.")
    try:
        whoami(key)
    except HfHubHTTPError as e:
        if e.response.status_code != 401:
            raise
        raise ValueError("Hugging Face does not know this key. Copy it once more, or make a new one.") from None
    agreed(key)
    login(key, skip_if_logged_in=False)
    return {}


def agreed(key: str | None = None):
    from huggingface_hub import auth_check
    from huggingface_hub.errors import GatedRepoError
    try:
        auth_check("kyutai/pocket-tts", token=key)
    except GatedRepoError:
        raise ValueError("One step is missing: open the Pocket TTS page, agree to its terms there, and try again.") from None


def fast_voice(req: dict) -> dict:
    """A copy of a cloned voice for the fast engine, from the clips it already has."""
    label, cfg = req["label"], config.load()
    v = cfg["voices"].get(label, {})
    refs = {k: x["ref"] for k, x in v.items() if isinstance(x, dict) and x.get("ref")} or ({"en": v["ref"]} if v.get("ref") else {})
    if not refs or v["engine"] == "pocket":
        raise ValueError("Only a cloned voice can get a fast copy.")
    new = label[:35] + "-fast"
    done = {"label": new, "langs": [k for k in refs if isinstance(v.get(k), dict)]}  # the languages it has a clip in
    if new in cfg["voices"]:
        return done
    if "pocket" not in cloners():
        raise ValueError("Connect Hugging Face first.")
    agreed()
    folder = clips() / new
    folder.mkdir(parents=True, mode=0o700)  # copies, so that each voice can be deleted without the other
    try:
        voice = {"engine": "pocket"}
        for lang, ref in refs.items():
            voice[lang] = {"ref": str(folder / f"{lang}.wav"), "lang": lang}  # Read4U 0.3.0 only finds the language here
            shutil.copyfile(Path(ref).expanduser(), voice[lang]["ref"])
        edit(lambda doc: _table(doc, "voices").update({new: voice}))
    except Exception:
        shutil.rmtree(folder)
        raise
    return done


def delete_voice(req: dict) -> dict:
    label, cfg = req["label"], config.load()
    if any(config.label(p, cfg, lang) == label for lang in LANGS for p in ("live", "studio")):
        raise ValueError("This voice is in use. Choose another one under “Who reads what” first.")

    def change(doc):
        if label not in doc.get("voices", {}):
            raise ValueError("This voice is built in and can't be deleted.")
        del doc["voices"][label]
        doc.get("tune", {}).pop(label, None)
    edit(change)
    ref = Path(cfg["voices"][label].get("ref", "")).expanduser()
    if ref.parent == clips():  # only clips this page saved, never the user's own files
        ref.unlink(missing_ok=True)
    own = [Path(x.get("ref", "")) for x in cfg["voices"][label].values() if isinstance(x, dict)]
    if (folder := clips() / label).parent == clips() and ((folder / "originals").is_dir() or any(f.parent == folder for f in own)):
        shutil.rmtree(folder)  # long recordings and what was learned from them, or the clips of a fast copy
    return {}


def set_profiles(req: dict) -> dict:
    cfg = config.load()
    device = req.get("device")
    if device is not None and device not in config.DEVICES:
        raise ValueError("Unknown device.")
    quality, threads = req.get("quality"), req.get("threads")
    if quality is not None and quality not in config.QUALITIES:
        raise ValueError("Unknown quality.")
    if threads is not None and (type(threads) is not int or not 0 <= threads <= 256):
        raise ValueError("Processor threads must be a whole number from 0 to 256.")
    theme = req.get("theme")
    if theme is not None and theme not in themes.NAMES:
        raise ValueError("Unknown theme.")
    for lang, chosen in req.get("profiles", {}).items():
        for profile, label in chosen.items():
            if lang not in LANGS or profile not in ("live", "studio"):
                raise ValueError("Unknown setting.")
            if label not in cfg["voices"] and label not in presets(lang):
                raise ValueError(f"There is no voice called {label}.")

    def change(doc):
        if device is not None:
            doc["device"] = device
        if quality is not None:
            doc["quality"] = quality
        if threads is not None:
            doc["threads"] = threads
        if theme is not None:
            doc["theme"] = theme
        for lang, chosen in req.get("profiles", {}).items():
            # English is the top level of the file, unless someone wrote a [lang.en] table by hand
            target = doc if lang == "en" and "en" not in doc.get("lang", {}) else _table(_table(doc, "lang"), lang)
            for profile, label in chosen.items():
                target[profile] = label
    edit(change)
    if theme is not None and device is quality is threads is None and not req.get("profiles"):
        return {}  # only the look changed: the daemon can keep its voices
    from .cli import request
    request("quit")  # the daemon keeps voices loaded; the next read starts it with the new ones
    return {}


def set_tune(req: dict) -> dict:
    """How one voice sounds. Only what is not normal is kept."""
    label, tune, cfg = req["label"], req["tune"], config.load()
    if label not in cfg["voices"] and not any(label in presets(lang) for lang in LANGS):
        raise ValueError(f"There is no voice called {label}.")
    allowed = config.settings(label, cfg)
    for k, v in tune.items():
        if not config.fits(k, v, allowed):
            raise ValueError(f"That is not a valid value for {k}.")
    kept = {k: v for k, v in tune.items() if v != allowed[k][2]}

    def change(doc):
        if kept:
            _table(doc, "tune")[label] = kept
        else:
            doc.get("tune", {}).pop(label, None)
    edit(change)
    from .cli import request
    request("tune")
    return {}


def set_preset(req: dict) -> dict:
    """A way to make books: a quality and a voice per language. What is not named stays as it is."""
    name, cfg = " ".join(str(req["name"]).split()), config.load()
    if not re.fullmatch(r"\w[\w -]{0,39}", name):  # apps put it into tags and file names
        raise ValueError("Give it a short name of letters and numbers.")
    if req.get("remove"):
        if name not in cfg["presets"]:
            raise ValueError(f"{name} can't be removed." if name in config.BOOKS else f"There is no preset called {name}.")
        edit(lambda doc: doc["presets"].pop(name))
        return {}
    quality, voices = req.get("quality"), req.get("voices") or {}
    if quality is not None and quality not in config.QUALITIES:
        raise ValueError(f"Quality is one of {', '.join(config.QUALITIES)}.")
    for lang, label in voices.items():
        if lang not in LANGS:
            raise ValueError("Unknown language.")
        if label not in ("live", "studio") and label not in cfg["voices"] and label not in presets(lang):
            raise ValueError(f"There is no voice called {label}.")
    new = config.books(cfg).get(name, {}) | voices | ({"quality": quality} if quality else {})
    edit(lambda doc: _table(doc, "presets").update({name: new}))
    return {}


def pause_books(req: dict) -> dict:
    unfinished.pause(req["on"] is True)
    return {}


def set_saying(req: dict) -> dict:
    """How to say a word; an empty `spoken` forgets it again."""
    word, spoken = " ".join(str(req["word"]).split()), " ".join(str(req.get("spoken", "")).split())
    if not 1 <= len(word) <= 60 or len(spoken) > 200:
        raise ValueError("Give a word or a name, and how to say it.")
    if spoken and not re.search(r"^\w.*\w$|^\w$", word):
        raise ValueError("The word has to start and end with a letter or number.")
    if not spoken and word not in config.sayings():
        raise ValueError(f"{word} is not in the list.")

    def change(doc):
        if spoken:
            _table(doc, "say")[word] = spoken
        else:
            del doc["say"][word]
    edit(change)
    return {}


READING = {  # setting -> is this value fine?
    "speed": lambda v: type(v) in (int, float) and .5 <= v <= 4,
    "caption": lambda v: type(v) is bool,
    "text_size": lambda v: type(v) is int and 14 <= v <= 60,
    "gpu_limit": lambda v: type(v) is int and 10 <= v <= 100,
    "font": lambda v: isinstance(v, str) and re.fullmatch(r"[\w \-]{0,60}", v),
    "focus": lambda v: type(v) is bool,
    "advanced": lambda v: type(v) is bool,
    "comic_order": lambda v: v in comic.ORDERS,
    "effects": lambda v: type(v) is bool,
    "skip": lambda v: isinstance(v, list) and all(x in SKIP for x in v),
}


def set_reading(req: dict) -> dict:
    for k, v in req.items():
        if k not in READING or not READING[k](v):
            raise ValueError(f"That is not a valid value for {k.replace('_', ' ')}.")
    edit(lambda doc: doc.update(req))
    if "speed" in req:  # the rest is read when it is needed
        from .cli import request
        request("speed", speed=req["speed"])
    return {}


COMICS = (*comic.ARCHIVES, *comic.PICTURES, ".pdf")
TYPES = (".pdf", ".epub", ".docx", ".html", ".htm", ".txt", ".md")


def chosen_file(req: dict) -> tuple[str, list[dict]]:
    """(name, chapters) of a file the page sent."""
    from . import sources
    name = Path(str(req["name"])).name
    if Path(name).suffix.lower() not in TYPES:
        raise ValueError("Choose a PDF, EPUB, Word, HTML or text file.")
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / ("file" + Path(name).suffix.lower())
        f.write_bytes(base64.b64decode(req["data"], validate=True))
        return name, sources.book(str(f))[1]


class Comic:
    """The comic that is being read, to show its pages in the window."""
    def __init__(self):
        self.book, self.key, self.tmp = None, "", None

    def read(self, req: dict) -> dict:
        path, tmp = str(req.get("text", "")), None
        if req.get("name"):
            name = Path(str(req["name"])).name
            if Path(name).suffix.lower() not in COMICS:
                raise ValueError("Choose a comic: a CBZ, CBR or PDF file, or a picture.")
            tmp = tempfile.TemporaryDirectory(prefix="r4u-window-", ignore_cleanup_errors=True)
            path = str(Path(tmp.name) / name)
            Path(path).write_bytes(base64.b64decode(req["data"], validate=True))
        book, key = comic.Book(path), "window:" + Path(path).name if tmp else str(Path(path).resolve())
        self.book, self.key, self.tmp = book, key, tmp
        reply = comic.read(book, key, start_over=bool(req.get("start_over")))
        if not reply.get("ok"):
            raise ValueError(reply.get("error", "That did not work."))
        if not reply["sentences"]:
            raise ValueError("Read4U found no speech bubbles in that.")
        return reply

    def page(self, n: int) -> dict:
        import pymupdf
        if not self.book or not 0 <= n < len(self.book.pages):
            raise ValueError("That page is not there.")
        a = self.book.picture(n)
        pic = pymupdf.Pixmap(pymupdf.csRGB, a.shape[1], a.shape[0], a.tobytes(), False)
        return {"picture": "data:image/jpeg;base64," + base64.b64encode(pic.tobytes("jpeg", jpg_quality=85)).decode(),
                "w": a.shape[1], "h": a.shape[0], "bubbles": [[b[k] for k in ("x", "y", "w", "h")] for b in self.book.known.get(n, [])]}


def read(req: dict) -> dict:
    """Read what the page sends: a file, text, a link, or what is marked or copied ("what": sel or clip)."""
    from .cli import request, source
    what = req.get("what")
    if req.get("name"):
        name, chapters = chosen_file(req)
        fields = {"chapters": chapters, "title": Path(name).stem, "key": "window:" + name}  # a browser hides the path
    else:
        fields = source(what if what in ("sel", "clip") else str(req.get("text", "")).strip())
    reply = request("say", **fields, start_over=bool(req.get("start_over")))
    if not reply.get("ok"):
        raise ValueError(reply.get("error", "That did not work."))
    if not reply["sentences"]:
        raise ValueError({"sel": "No text is marked. Mark some text in any app first, then press this again.",
                          "clip": "No text is copied. Copy some text first, then press this again."}.get(
                              what, "There is nothing to read in that."))
    return reply


def control(req: dict) -> dict:
    from .cli import request
    cmd, after = req.get("cmd"), req.get("after")
    if cmd == "sleep" and (after in ("end", "off") or type(after) is int and 1 <= after <= 1440):
        return request(cmd, after=after)
    if cmd in ("pause", "resume", "stop", "next", "back"):
        return request(cmd)
    raise ValueError("Unknown command.")


def screen(req: dict) -> dict:
    """Hover to read, draw a box, auto read for games, or the comic on the screen."""
    if req.get("cmd") not in ("look", "box", "watch", "comic") or not look.available():
        raise ValueError("Reading from the screen does not work on this desktop.")
    subprocess.Popen([sys.executable, "-m", "read4u.cli", req["cmd"]], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return {}


def set_orca(req: dict) -> dict:
    orca.main(["on" if req["on"] is True else "off"])
    return {}


class Preview:
    """Keeps the last tried voice loaded, so trying it again is quick."""
    def __init__(self):
        self.lock, self.key, self.engine = threading.Lock(), None, None
        self.waiting = set()  # someone pressed Play: a book steps aside after its sentence

    def drop(self):
        self.engine = self.key = None

    def load(self, label: str, lang: str, quality: str | None = None):
        """Call it with the lock held."""
        opts = config.voice(label, lang=lang, quality=quality)
        tune = opts.pop("tune", {})  # that needs no other model
        if self.key != opts:
            old, name = self.key or {}, opts["engine"]
            rest = [{k: v for k, v in o.items() if k not in ("voice", "style")} for o in (old, opts)]
            if hasattr(self.engine, "pick") and rest[0] == rest[1] and "ref" not in opts:
                self.engine.pick(opts.get("voice") or opts.get("style"))  # same model, other preset
                self.key, self.engine.tune = opts, tune
                return self.engine
            self.key = None
            # Kokoro's voices share one model, and so do VoxCPM2's that weren't trained apart
            if name not in ("kokoro", "voxcpm") or name != old.get("engine") or old.get("lora") != opts.get("lora"):
                self.engine = None  # free the old model before loading the next
            kw = dict(opts)
            self.engine, self.key = engines.load(kw.pop("engine"), **kw), opts
        self.engine.tune = tune
        return self.engine

    def wav(self, label: str, lang: str, text: str) -> bytes:
        import numpy as np
        from .textprep import script
        if not text.strip() and label in presets(lang) and sample(label, lang).exists() and not config.tuned(label, config.load()):
            import soundfile
            audio, rate = soundfile.read(sample(label, lang), dtype="float32")
            return engines.wav_bytes(engines.even(audio), rate)
        text = text if text.strip() else intro(label, lang)
        me = object()
        self.waiting.add(me)
        with self.lock:
            self.waiting.discard(me)
            self.load(label, lang)
            parts = []
            for s, pause in script(text[:1000], lang):
                parts += [engines.speak(self.engine, s, lang=lang)[0], np.zeros(int(engines.pause(self.engine, pause) * self.engine.rate), np.float32)]
            if not parts:
                raise ValueError("Type something to read.")
            return engines.wav_bytes(np.concatenate(parts), self.engine.rate)


class Saver:
    """Turns one file or text at a time into an MP3 in the music folder, while the page shows how far it is.
    What was stopped, by the button or by a power cut, stays listed until it is finished or removed."""
    def __init__(self, preview: Preview):
        self.preview, self.job = preview, {}

    def left(self) -> int | None:
        return self.book.left(self.job["done"]) if self.job.get("running") else None

    def start(self, req: dict) -> dict:
        from .cli import one_file
        from .textprep import language
        if req.get("stop"):
            if self.job.get("running"):
                self.job["stopped"] = True
            return self.job
        if req.get("remove"):
            unfinished.job(req["remove"])[0].forget()
            return self.job
        if self.job.get("running"):
            raise ValueError("Something is being saved already.")
        if req.get("go_on"):
            return self.make(*unfinished.job(req["go_on"]))
        name, text = "", str(req.get("text", "")).strip()
        if req.get("name"):
            name, chapters = chosen_file(req)
        else:
            chapters = [{"title": "", "text": text}]
        lang = language("\n".join(c["text"][:4000] for c in chapters[:5]))
        lines = one_file(chapters, lang)
        if not lines:
            raise ValueError("There is nothing to read in that.")
        title = Path(name).stem or text[:40]
        stem = re.sub(r"[^\w .-]+", "", title).strip(" .")[:80] or "Read4U"
        folder = music() / "Read4U"
        folder.mkdir(parents=True, exist_ok=True)
        label, quality = config.label(str(req.get("voice") or "studio"), config.load(), lang), None
        if req.get("preset"):
            label, quality = config.book(req["preset"], lang)
        todo = {"title": title, "tag": title, "lang": lang, "label": label, "quality": quality, "path": str(folder / f"{stem}.mp3")}
        return self.make(unfinished.Book.of(config.voice(label, lang=lang, quality=quality), lines, **todo), {**todo, "lines": lines})

    def make(self, book: unfinished.Book, todo: dict) -> dict:
        from .cli import save_audio
        config.voice(todo["label"], lang=todo["lang"])  # a voice that is gone shows up now, not in the thread
        path, lines = Path(todo["path"]), todo["lines"]
        path.parent.mkdir(parents=True, exist_ok=True)
        out = next(p for n in range(1, 10000) if not (p := path.with_stem(path.stem + (f" ({n})" if n > 1 else ""))).exists())
        self.book, self.job = book, {"running": True, "done": 0, "total": len(lines), "path": str(out), "id": book.folder.name}
        job = self.job

        def progress(done, _):
            job.update(done=done)
            if job.get("stopped"):
                raise unfinished.Stopped
            if unfinished.held_up() or self.preview.waiting:
                raise unfinished.Paused

        def attempt() -> bool:
            """False when it was stopped or paused."""
            try:
                with self.preview.lock:
                    save_audio(self.preview.load(todo["label"], todo["lang"], todo.get("quality")), todo["tag"], lines, out, book, progress)
                job.pop("stopped", None)  # pressed during the last sentence
            except (unfinished.Stopped, unfinished.Paused):
                return False
            except (Exception, SystemExit) as e:
                job["error"] = str(e) or type(e).__name__
            return True

        def run():
            try:
                voice = config.voice(todo["label"], lang=todo["lang"], quality=todo.get("quality"))
                big = card.needs(voice["engine"], voice.get("device", "auto"))
            except (Exception, SystemExit):  # attempt() runs into it too, and tells the page
                big = False
            while True:
                job["waiting"] = True
                book.wait(lambda: job.get("stopped"), big)
                job["waiting"] = False
                if job.get("stopped") or attempt():
                    break
                if self.preview.waiting and not (job.get("stopped") or unfinished.held_up()):
                    while self.preview.waiting:  # until Play has the lock; the voice stays loaded, it may be the same one
                        time.sleep(.02)
                    continue
                with self.preview.lock:  # whoever stops it wants the graphics card for something else
                    self.preview.drop()
                    engines.free()
            book.file = None  # nobody makes it any more
            job["running"] = False
        threading.Thread(target=run, daemon=True).start()
        return job


class Learner:
    """Makes a voice from long recordings, see recordings.py. That runs as its own process; this follows it."""
    def __init__(self, preview: Preview):
        self.preview, self.job, self.proc = preview, {}, None
        self._lock = threading.Lock()

    def upload(self, req: dict) -> dict:
        if req.get("consent") is not True:
            raise ValueError("Only use recordings of someone who agreed to it.")
        if self.job.get("running"):
            raise ValueError("Read4U is still working on the recordings before. Wait until that is done.")
        label = new_label(req["voice"])
        folder = clips() / label
        if not (folder / "originals").is_dir() and (label in config.load()["voices"] or (clips() / f"{label}.wav").exists()):
            raise ValueError(f"There is already a voice called {label}.")
        audio = recordings.decode(base64.b64decode(req["data"], validate=True))
        if len(audio) < 3 * recordings.RATE:
            raise ValueError("This recording is shorter than 3 seconds.")
        name = re.sub(r"[^\w-]+", "-", Path(str(req["name"])).stem)[:60] or "recording"
        (folder / "originals").mkdir(parents=True, exist_ok=True, mode=0o700)
        folder.chmod(0o700)
        (folder / "originals" / f"{name}.wav").write_bytes(engines.wav_bytes(audio, recordings.RATE))
        return {"label": label, "minutes": round(len(audio) / recordings.RATE / 60, 1)}

    def start(self, req: dict) -> dict:
        from .cli import request
        with self._lock:
            if req.get("stop"):
                if self.job.get("running"):
                    self.job["stopped"] = True
                    self.proc.terminate()
                return self.job
            if self.job.get("running"):
                raise ValueError("Read4U is still working on the recordings before.")
            label = new_label(req["voice"])
            if not any((clips() / label / "originals").glob("*.wav")):
                raise ValueError("Choose the recordings first.")
            with self.preview.lock:  # the graphics card has no room for two of these models
                self.preview.drop()
                engines.free()
            request("quit")
            self.log = tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace")
            self.proc = subprocess.Popen(
                [sys.executable, "-m", "read4u.recordings", label], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=self.log, text=True, encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                env={"OMP_NUM_THREADS": str(max(1, (os.cpu_count() or 2) // 2)), **os.environ, "PYTHONIOENCODING": "utf-8"})
            self.job = {"running": True, "label": label, "stage": "listen", "part": 0}
        threading.Thread(target=self._follow, daemon=True).start()
        return self.job

    def _follow(self):
        from .cli import request
        for line in self.proc.stdout:
            try:
                self.job.update(json.loads(line))
            except ValueError:  # something a library printed
                pass
        if self.proc.wait() and not self.job.get("stopped"):
            self.log.seek(0)
            lines = [x.strip() for x in self.log if x.strip()]
            print(*lines[-40:], sep="\n", file=sys.stderr)
            self.job["error"] = lines[-1][:300] if lines else "It stopped without a reason."
        self.log.close()
        label = self.job["label"]
        if (self.job.get("error") or self.job.get("stopped")) and label not in config.load()["voices"]:
            shutil.rmtree(clips() / label, ignore_errors=True)  # no voice came of it, so nobody could delete these later
        request("quit")  # the daemon may have the voice as it was before
        self.job["running"] = False


def music() -> Path:
    if shutil.which("xdg-user-dir"):
        found = subprocess.run(["xdg-user-dir", "MUSIC"], capture_output=True, text=True).stdout.strip()
        if found and Path(found) != Path.home():  # that is its answer when none is set
            return Path(found)
    folder = Path.home() / "Music"
    if parts.FLATPAK and not os.access(folder, os.W_OK):  # it may only write to a music folder the desktop has set
        return Path(os.environ["XDG_DATA_HOME"])
    return folder


def make_server(port: int = 0, token: str = "") -> tuple[ThreadingHTTPServer, str]:
    token, preview = token or secrets.token_urlsafe(24), Preview()
    page = Path(__file__).with_name("ui.html").read_bytes()
    saver, learner, shown = Saver(preview), Learner(preview), Comic()

    def restart():  # new packages: main() starts the program again under the same address
        server.restart = True
        server.shutdown()
    installer = parts.Installer(restart)

    def now():
        from .cli import request
        st = request("status")
        st["comic"] = bool(shown.book and st.get("at") and st["key"] == shown.key)
        return {**st, "current": f"error: {server.failed}"} if server.failed and not st["speaking"] else st

    def fresh(fn):
        def run(req):
            if installer.job.get("running"):
                raise ValueError("Read4U is adding a new part. Reading works again when that is done.")
            if learner.job.get("running") and req.get("cmd") not in ("look", "box"):
                raise ValueError("Read4U is learning a voice. Reading works again when that is done.")
            server.failed = ""
            return fn(req)
        return run
    def open_any(req):
        what = str(req.get("name") or req.get("text", ""))
        comes = req.get("comic") or len(what) < 4000 and comic.is_comic(what) and (req.get("name") or os.path.isfile(what))
        return shown.read(req) if comes else read(req)
    actions = {"/api/read": fresh(open_any), "/api/control": control, "/api/screen": fresh(screen), "/api/orca": set_orca,
               "/api/parts": installer.start,
               "/api/save": saver.start, "/api/voice": add_voice, "/api/delete": delete_voice, "/api/fast": fast_voice, "/api/connect": connect,
               "/api/profiles": set_profiles,
               "/api/reading": set_reading, "/api/say": set_saying, "/api/tune": set_tune,
               "/api/preset": set_preset, "/api/books": pause_books,
               "/api/recording": learner.upload, "/api/learn": learner.start}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, code: int, body: bytes, kind: str = "application/json"):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def api(self, fn):
            if not secrets.compare_digest(self.headers.get("X-Token", "").encode(), token.encode()):
                return self.reply(403, b'{"error": "This window is too old. Close it and open Read4U again."}')
            server.busy += 1
            try:
                out = fn()
                kind, body = ("audio/wav" if out[:4] == b"RIFF" else "audio/mpeg", out) if isinstance(out, bytes) else ("application/json", json.dumps(out).encode())
                self.reply(200, body, kind)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the page was closed while a preview was being made
            except (Exception, SystemExit) as e:
                if not isinstance(e, (ValueError, SystemExit)):
                    traceback.print_exc()
                self.reply(400, json.dumps({"error": str(e).removeprefix("r4u: ") or type(e).__name__}).encode())
            finally:
                server.busy -= 1
                server.seen = time.monotonic()

        def do_GET(self):
            if self.path == "/":
                self.reply(200, page, "text/html; charset=utf-8")
            elif self.path == "/api/state":
                self.api(state)
            elif self.path == "/api/job":
                self.api(lambda: {**saver.job, "left": saver.left(), "paused": unfinished.paused()})
            elif self.path == "/api/unfinished":
                self.api(lambda: (lambda now: {"making": [b for b in now if b["pid"] != os.getpid()],
                                               "unfinished": [b for b in unfinished.listed() if b["id"] not in [m["id"] for m in now]
                                                              and not (saver.job.get("running") and saver.job["id"] == b["id"])]})(unfinished.making()))
            elif self.path == "/api/now":
                self.api(now)
            elif re.fullmatch(r"/api/page/\d{1,5}", self.path):
                self.api(lambda: shown.page(int(self.path.rpartition("/")[2])))
            elif self.path == "/api/parts":
                self.api(installer.progress)
            elif self.path == "/api/learn":
                self.api(lambda: learner.job)
            elif self.path == "/script":
                self.reply(200, recordings.page().encode(), "text/html; charset=utf-8")
            elif self.path == "/font" and Path(os.environ.get("READ4U_OPENDYSLEXIC", "")).is_file():
                self.reply(200, Path(os.environ["READ4U_OPENDYSLEXIC"]).read_bytes(), "font/otf")
            else:
                self.reply(404, b"{}")

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_BODY:
                self.close_connection = True
                return self.reply(413, b'{"error": "That file is too large."}')
            body = self.rfile.read(size)
            if self.path == "/api/ping":
                return self.api(dict)
            if self.path == "/api/preview":
                return self.api(lambda: (lambda r: preview.wav(r["label"], r["lang"], r["text"]))(json.loads(body)))
            if self.path in actions:
                return self.api(lambda: actions[self.path](json.loads(body)))
            self.reply(404, b"{}")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.busy, server.seen, server.saver, server.learner = 0, time.monotonic(), saver, learner
    threading.Thread(target=card.lend, args=(preview.lock, lambda: bool(preview.waiting), preview.drop), daemon=True).start()
    server.installer, server.restart, server.failed, server.open = installer, False, "", open_any
    return server, token


def window(url: str):
    """The page in a window of its own (a Chromium-family browser's app mode), else a browser tab."""
    edge = Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"
    for exe in ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome", "brave", "vivaldi", "msedge"):
        found = shutil.which(exe) or (str(edge) if exe == "msedge" and edge.exists() else None)
        if found:
            subprocess.Popen([found, f"--app={url}", "--window-size=760,900"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
    webbrowser.open(url)


def main(files: list[str] = (), view: str = "listen"):
    """The window, open at `view`; `files` (from "Open with" in a file manager) are read right away.
    A graphics driver that crashes takes its whole program down. So the server is a process of its own, and this one
    starts it again under the same address."""
    if "READ4U_PAGE" in os.environ:
        return serve(files, view)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    token = secrets.token_urlsafe(24)
    env, run = {**os.environ, "READ4U_PAGE": f"{port}:{token}"}, [sys.executable, "-m", "read4u.cli", "setup"]
    proc = subprocess.Popen([*run, *files], env=env)
    signal.signal(signal.SIGTERM, lambda *_: proc.terminate())

    def show():
        for _ in range(600):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                return window(f"http://127.0.0.1:{port}/#{token}/{view}")
            except OSError:  # not up yet
                time.sleep(.1)
    threading.Thread(target=show, daemon=True).start()
    while True:
        start = time.monotonic()
        try:
            code = proc.wait()
        except KeyboardInterrupt:
            proc.wait()
            return
        crashed = code < 0 and -code not in (1, 2, 15) or code > 255  # 1, 2, 15: someone ended it; Windows has large numbers
        if not crashed or time.monotonic() - start < 5:
            sys.exit(code)
        proc = subprocess.Popen(run, env={**env, "READ4U_CRASHED": "1"})


def serve(files: list[str], view: str):
    """The window's server."""
    keep_log()
    port, _, token = os.environ.pop("READ4U_PAGE", "0:").partition(":")
    server, token = make_server(int(port), token)

    def watch():
        while (server.busy or server.saver.job.get("running") or server.installer.job.get("running")
               or server.learner.job.get("running")
               or time.monotonic() - server.seen < IDLE):
            time.sleep(5)
        server.shutdown()
    threading.Thread(target=watch, daemon=True).start()

    def open_file():
        try:
            server.open({"text": files[0]})
        except (Exception, SystemExit) as e:  # the page shows it
            server.failed = str(e).removeprefix("r4u: ") or type(e).__name__
    if os.environ.pop("READ4U_CRASHED", None):
        server.failed = "The voice crashed and Read4U started again. Please try once more."
    if files:
        threading.Thread(target=open_file, daemon=True).start()
    # after "#", so the token never reaches a server log or a referrer
    url = f"http://127.0.0.1:{server.server_address[1]}/#{token}/{view}"
    print(f"Read4U: {url}\nIt closes by itself a few minutes after you close the page (or press Ctrl+C).", flush=True)
    if port == "0":  # else the page is open already
        window(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()
    if server.restart:
        run = [os.environ["READ4U_RUN"]] if os.environ.get("READ4U_RUN") else [sys.executable, "-m", "read4u.cli"]
        env = {**os.environ, "READ4U_PAGE": f"{server.server_address[1]}:{token}"}
        if sys.platform == "win32":  # exec is a new process there too, but breaks paths with spaces and hides errors
            subprocess.Popen([*run, "setup"], env=env, creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            os.execve(run[0], [*run, "setup"], env)
