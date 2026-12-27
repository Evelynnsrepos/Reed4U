"""~/.config/read4u/config.toml (Windows: %APPDATA%\\read4u\\config.toml). Example:

    live = "kokoro"          # hotkey and shell: must start fast
    device = "auto"          # auto (GPU when there is one), gpu or cpu; `r4u device cpu` switches
    speed = 1.0              # reading speed, 0.5 to 4; `r4u speed 1.5` or `r4u speed +`. Audiobooks stay at 1
    caption = true           # a strip with the sentence being read, for the hotkey (Wayland with Quickshell)
    text_size = 26           # in that strip, 14 to 60
    font = "OpenDyslexic"    # in that strip; empty: the theme's font
    focus = false            # hover to read: darken everything but the line being read
    skip = ["citations", "urls", "brackets"]   # leave these out when reading; default: read everything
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

    [voices.sam]             # one voice with a clip per language (the window makes these from long recordings)
    engine = "voxcpm"
    lora = "~/.config/read4u/voices/sam/trained"   # what VoxCPM2 learned from all of them
    de = { ref = "~/de.wav", ref_text = "Was ich sage." }
    en = { ref = "~/en.wav", ref_text = "What I say." }

    [tune."kokoro:af_heart"] # one voice the way you like it, wherever it reads (Voices, Adjust in the window)
    speed = 1.1              # 0.5 to 2, on top of the reading speed
    pitch = -2               # half tones, -6 (deeper) to 6 (higher)
    pause = 1.5              # the pauses between sentences, 0 to 3 times as long
    volume = 1.2             # 0.3 to 3

    [say]                    # how to say a word: small letters fit any case; `r4u pronounce` edits this
    niri = "neary"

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
TUNE = {"speed": (.5, 2, 1), "pitch": (-6, 6, 0), "pause": (0, 3, 1), "volume": (.3, 3, 1)}  # lowest, highest, normal
DEFAULT = {"live": "kokoro", "device": "auto", "quality": "auto", "threads": 0,
           "caption": True, "text_size": 26, "font": "", "focus": False, "skip": [],
           "voices": {"kokoro": {"engine": "kokoro"}, "voxcpm": {"engine": "voxcpm"},
                      "pocket-de": {"engine": "pocket", "lang": "de"}},
           "say": {}, "tune": {},
           "lang": {"de": {"live": "pocket-de" if POCKET else "voxcpm", "studio": "voxcpm"},
                    # Kokoro's own voices; ja and zh need the extra of that name
                    "es": {"live": "kokoro:ef_dora"}, "fr": {"live": "kokoro:ff_siwis"}, "it": {"live": "kokoro:if_sara"},
                    "pt": {"live": "kokoro:pf_dora"}, "hi": {"live": "kokoro:hf_alpha"},
                    "ja": {"live": "kokoro:jf_alpha"}, "zh": {"live": "kokoro:zf_xiaobei"}}}


# what the voices in DEFAULT are called among the presets
STANDARD = {"kokoro": "kokoro:af_heart", "pocket-de": "pocket:juergen", "voxcpm": "voxcpm:a calm, warm woman"}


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


def preset(name: str, cfg: dict) -> str:
    """The preset behind a standard voice, unless the config file changed that voice. Other names pass through."""
    return STANDARD[name] if name in STANDARD and cfg["voices"][name] == DEFAULT["voices"][name] else name


def speed(cfg: dict | None = None) -> float:
    try:
        return min(max(float((cfg or load()).get("speed", 1)), .5), 4.0)
    except (TypeError, ValueError):
        return 1.0


def sayings(cfg: dict | None = None) -> dict[str, str]:
    table = (cfg or load())["say"]
    return {k: v for k, v in table.items() if k and isinstance(v, str)} if isinstance(table, dict) else {}


def tuned(label: str, cfg: dict) -> dict:
    """What [tune."LABEL"] changes about a voice, without values that make no sense."""
    table = cfg["tune"].get(preset(label, cfg)) if isinstance(cfg["tune"], dict) else None
    return {k: v for k, v in table.items() if k in TUNE and type(v) in (int, float)
            and TUNE[k][0] <= v <= TUNE[k][1] and v != TUNE[k][2]} if isinstance(table, dict) else {}


def skip(cfg: dict | None = None) -> tuple:
    chosen = (cfg or load())["skip"]
    return tuple(chosen) if isinstance(chosen, list) else ()


def voice(name: str, cfg: dict | None = None, lang: str = "en") -> dict:
    """A profile ("live", "studio") or a voice label -> {"engine": ..., options...}."""
    cfg = cfg or load()
    quality = cfg.get("quality", "auto")
    if quality not in QUALITIES[1:]:
        quality = "balanced" if name == "live" else "best"
    threads = cfg.get("threads", 0)
    name = label(name, cfg, lang)
    tune = tuned(name, cfg)
    if name == "voxcpm":  # with neither a clip nor a description, it makes up a new speaker for every sentence
        name = preset(name, cfg)
    engine, _, value = name.partition(":")  # shortcut for trying voices: "kokoro:bf_emma", "voxcpm:a calm narrator"
    device = DEVICES.get(str(cfg.get("device", "auto")), "auto")
    if value:
        v = {"engine": engine, {"kokoro": "voice", "voxcpm": "style", "chatterbox": "variant"}.get(engine, "voice"): value}
        if engine == "pocket":
            v["lang"] = lang  # one model per language
        if engine == "voxcpm":
            from . import ui
            if (clip := ui.sample(name, lang)).exists():  # a description alone gives each sentence a slightly different speaker
                v = {"engine": engine, "ref": str(clip), "ref_text": ui.intro(name, lang)}
    elif name in cfg["voices"]:
        v = dict(cfg["voices"][name])
        own = {k: v.pop(k) for k in list(v) if isinstance(v[k], dict)}  # a clip per language
        v |= own.get(lang) or next(iter(own.values()), {})
    else:
        raise SystemExit(f"r4u: no voice {name!r} in {path()}")
    # only what differs from the engines' defaults; a voice may pin its own values
    extra = {"device": device} if device != "auto" else {}
    if quality != "best":
        extra["quality"] = quality
    if isinstance(threads, int) and threads > 0:
        extra["threads"] = threads
    if tune:
        extra["tune"] = tune
    return {**extra, **v}
