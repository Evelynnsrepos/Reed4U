"""~/.config/read4u/config.toml (Windows: %APPDATA%\\read4u\\config.toml). Example:

    live = "kokoro"          # hotkey and shell: must start fast
    device = "auto"          # auto (GPU when there is one), gpu or cpu; `r4u device cpu` switches
    speed = 1.0              # reading speed, 0.5 to 4; `r4u speed 1.5` or `r4u speed +`. Audiobooks stay at 1
    caption = true           # a strip with the sentence being read, for the hotkey (Wayland with Quickshell)
    text_size = 26           # in that strip, 14 to 60
    font = "OpenDyslexic"    # in that strip; empty: the theme's font
    focus = false            # hover to read: darken everything but the line being read
    skip = ["citations", "urls", "brackets"]   # leave these out when reading; default: read everything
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
    live = "vox-me-de"
    studio = "vox-me-de"
"""
import os
import sys
import tomllib
from pathlib import Path

DEVICES = {"auto": "auto", "gpu": "cuda", "cpu": "cpu"}  # what users write -> what torch calls it
DEFAULT = {"live": "kokoro", "device": "auto", "caption": True, "text_size": 26, "font": "", "focus": False, "skip": [],
           "voices": {"kokoro": {"engine": "kokoro"}, "voxcpm": {"engine": "voxcpm"}},
           "lang": {"de": {"live": "voxcpm", "studio": "voxcpm"}}}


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


def speed(cfg: dict | None = None) -> float:
    try:
        return min(max(float((cfg or load()).get("speed", 1)), .5), 4.0)
    except (TypeError, ValueError):
        return 1.0


def skip(cfg: dict | None = None) -> tuple:
    chosen = (cfg or load())["skip"]
    return tuple(chosen) if isinstance(chosen, list) else ()


def voice(name: str, cfg: dict | None = None, lang: str = "en") -> dict:
    """A profile ("live", "studio") or a voice label -> {"engine": ..., options...}."""
    cfg = cfg or load()
    name = label(name, cfg, lang)
    engine, _, value = name.partition(":")  # shortcut for trying voices: "kokoro:bf_emma", "voxcpm:a calm narrator"
    device = DEVICES.get(str(cfg.get("device", "auto")), "auto")
    if value:
        v = {"engine": engine, {"kokoro": "voice", "voxcpm": "style", "chatterbox": "variant"}.get(engine, "voice"): value}
    elif name in cfg["voices"]:
        v = dict(cfg["voices"][name])
    else:
        raise SystemExit(f"r4u: no voice {name!r} in {path()}")
    return v if device == "auto" else {"device": device, **v}  # a voice may pin its own device
