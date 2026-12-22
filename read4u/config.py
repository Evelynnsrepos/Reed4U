"""~/.config/read4u/config.toml (Windows: %APPDATA%\\read4u\\config.toml). Example:

    live = "kokoro"          # hotkey and shell: must start fast
    device = "auto"          # auto (GPU when there is one), gpu or cpu; `r4u device cpu` switches
    quality = "auto"         # auto (hotkey balanced, audiobooks best), best, balanced or fast; `r4u quality fast`
    threads = 0              # processor threads for the voices; 0: as many as the voice wants
    theme = "material"       # or marathon, custom, follow-mrthn, follow-noctalia (see themes.py)
    studio = "vox-me"        # audiobooks: best quality, speed doesn't matter

    [voices.kokoro]
    engine = "kokoro"
    voice = "af_heart"

    [voices.vox-me]
    engine = "voxcpm"
    ref = "~/.config/read4u/me.wav"
    ref_text = "What I say in me.wav, word for word."

    [lang.de]                # German text goes to these (Kokoro has no German voice)
    live = "pocket-de"       # fast on any processor
    studio = "vox-me-de"
"""
import os
import sys
import tomllib
from importlib.util import find_spec
from pathlib import Path

DEVICES = {"auto": "auto", "gpu": "cuda", "cpu": "cpu"}  # what users write -> what torch calls it
QUALITIES = ("auto", "best", "balanced", "fast")
POCKET = find_spec("pocket_tts") is not None  # an extra: without it German stays with VoxCPM2
DEFAULT = {"live": "kokoro", "device": "auto", "quality": "auto", "threads": 0,
           "voices": {"kokoro": {"engine": "kokoro"}, "voxcpm": {"engine": "voxcpm"},
                      "pocket-de": {"engine": "pocket", "lang": "de"}},
           "lang": {"de": {"live": "pocket-de" if POCKET else "voxcpm", "studio": "voxcpm"}}}


def app() -> str:
    """READ4U_APP=tympanicz (or `r4u --app tympanicz`): that app's own settings, voices and daemon,
    apart from yours. Empty: the shared Read4U setup."""
    return "".join(c for c in os.environ.get("READ4U_APP", "").lower() if c.isalnum() or c in "-_")[:40]


def home(base: Path) -> Path:
    """read4u/ under base, or read4u/apps/NAME/ for an app's own setup."""
    return base / "read4u" / "apps" / app() if app() else base / "read4u"


def path() -> Path:
    if sys.platform == "win32":
        return home(Path(os.environ.get("APPDATA", Path.home()))) / "config.toml"
    return home(Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))) / "config.toml"


def load() -> dict:
    p = path()
    cfg = tomllib.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    langs = {k: {**DEFAULT["lang"].get(k, {}), **v} for k, v in {**DEFAULT["lang"], **cfg.get("lang", {})}.items()}
    return {**DEFAULT, **cfg, "voices": {**DEFAULT["voices"], **cfg.get("voices", {})}, "lang": langs}


def label(name: str, cfg: dict, lang: str = "en") -> str:
    """The voice a profile uses for a language; [lang.<lang>] in the config wins. Other names pass through."""
    if name not in ("live", "studio"):
        return name
    per_lang = cfg["lang"].get(lang, {})
    return per_lang.get(name) or per_lang.get("live") or cfg.get(name) or cfg["live"]  # no studio voice yet: the live one


def voice(name: str, cfg: dict | None = None, lang: str = "en") -> dict:
    """A profile ("live", "studio") or a voice label -> {"engine": ..., options...}."""
    cfg = cfg or load()
    quality = cfg.get("quality", "auto")
    if quality not in QUALITIES[1:]:
        quality = "balanced" if name == "live" else "best"
    threads = cfg.get("threads", 0)
    name = label(name, cfg, lang)
    engine, _, value = name.partition(":")  # shortcut for trying voices: "kokoro:bf_emma", "voxcpm:a calm narrator"
    device = DEVICES.get(str(cfg.get("device", "auto")), "auto")
    if value:
        v = {"engine": engine, {"kokoro": "voice", "voxcpm": "style", "chatterbox": "variant"}.get(engine, "voice"): value}
    elif name in cfg["voices"]:
        v = dict(cfg["voices"][name])
    else:
        raise SystemExit(f"r4u: no voice {name!r} in {path()}")
    # only what differs from the engines' defaults; a voice may pin its own values
    extra = {"device": device} if device != "auto" else {}
    if quality != "best":
        extra["quality"] = quality
    if isinstance(threads, int) and threads > 0:
        extra["threads"] = threads
    return {**extra, **v}
