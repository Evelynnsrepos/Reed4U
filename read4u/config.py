"""~/.config/read4u/config.toml (Windows: %APPDATA%\\read4u\\config.toml). Example:

    live = "kokoro"          # hotkey and shell: must start fast
    device = "auto"          # auto (GPU when there is one), gpu or cpu; `r4u device cpu` switches
    speed = 1.0              # reading speed, 0.5 to 4; `r4u speed 1.5` or `r4u speed +`. Audiobooks stay at 1
    caption = true           # a strip with the sentence being read, for the hotkey (Wayland with Quickshell)
    text_size = 26           # in that strip, 14 to 60
    font = "OpenDyslexic"    # in that strip; empty: the theme's font
    focus = false            # hover to read: darken everything but the line being read
    skip = ["citations", "urls", "brackets"]   # leave these out when reading; default: read everything
    comic_order = "auto"     # comics: read from the left, from the right (manga), or auto: black and white is manga
    effects = true           # comics: moods and sound effects
    quality = "auto"         # auto (hotkey balanced, audiobooks best), best, balanced or fast; `r4u quality fast`
    threads = 0              # processor threads for the voices; 0: as many as the voice wants
    gpu_limit = 100          # percent of the graphics card that books may use, 10 to 100; `r4u gpu 50` keeps the PC usable
    theme = "system"         # or material, marathon, custom, follow-mrthn, follow-noctalia (see themes.py)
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
    bass = 3                 # and treble: -12 to 12 decibels. More of what a voice can do: SETTINGS below

    [presets.night]          # a way to make books, for `r4u save --preset night`; "best" and "fast" are always there
    quality = "best"         # auto, best, balanced or fast
    en = "vox-me"            # a voice per language; "live" and "studio" are the ones above. Not named: studio
    de = "pocket:juergen"

    [say]                    # how to say a word: small letters fit any case; `r4u pronounce` edits this
    niri = "neary"

    [lang.de]                # German text goes to these (Kokoro has no German voice)
    live = "pocket-de"       # fast on any processor
    studio = "vox-me-de"
"""
import os
import re
import sys
import tomllib
from importlib.util import find_spec
from pathlib import Path

DEVICES = {"auto": "auto", "gpu": "cuda", "cpu": "cpu"}  # what users write -> what torch calls it
QUALITIES = ("auto", "best", "balanced", "fast")
POCKET = find_spec("pocket_tts") is not None  # an extra: without it German stays with VoxCPM2
# what [tune] can change: lowest, highest, normal
TUNE = {"speed": (.5, 2, 1), "pitch": (-6, 6, 0), "pause": (0, 3, 1), "volume": (.3, 3, 1),
        "bass": (-12, 12, 0), "treble": (-12, 12, 0)}
SETTINGS = {  # what only some engines have, under the engine's own names. steps 0: as `quality` says; noise_clamp 0: off
    "kokoro": {"mix_with": ("", "", ""), "mix": (0, 1, 0)},  # another of its voices, and how much of it
    "pocket": {"temp": (.05, 1, .3), "steps": (1, 10, 1), "eos_threshold": (-8, 0, -4), "noise_clamp": (0, 5, 0)},
    "voxcpm": {"cfg": (1, 4, 2), "steps": (0, 30, 0), "seed": (0, 9999, 42)},
    "chatterbox": {"temperature": (.1, 1.5, .8), "top_p": (.1, 1, .95), "top_k": (1, 2000, 1000), "repetition_penalty": (1, 3, 1.2)},
    "chatterbox multilingual": {"exaggeration": (.1, 2, .5), "cfg_weight": (0, 1, .5), "temperature": (.1, 1.5, .8),
                                "top_p": (.1, 1, 1), "min_p": (0, .5, .05), "repetition_penalty": (1, 3, 2)},
    "qwen": {"temperature": (.1, 1.5, .9), "top_p": (.1, 1, 1), "top_k": (1, 200, 50), "repetition_penalty": (1, 2, 1.05)},
}
DEFAULT = {"live": "kokoro", "device": "auto", "quality": "auto", "threads": 0, "gpu_limit": 100,
           "caption": True, "text_size": 26, "font": "", "focus": False, "skip": [], "advanced": False,
           "comic_order": "auto", "effects": True,
           "voices": {"kokoro": {"engine": "kokoro"}, "voxcpm": {"engine": "voxcpm"},
                      "pocket-de": {"engine": "pocket", "lang": "de"}},
           "say": {}, "tune": {}, "presets": {},
           "lang": {"de": {"live": "pocket-de" if POCKET else "voxcpm", "studio": "voxcpm"},
                    # Kokoro's own voices; ja and zh need the extra of that name
                    "es": {"live": "kokoro:ef_dora"}, "fr": {"live": "kokoro:ff_siwis"}, "it": {"live": "kokoro:if_sara"},
                    "pt": {"live": "kokoro:pf_dora"}, "hi": {"live": "kokoro:hf_alpha"},
                    "ja": {"live": "kokoro:jf_alpha"}, "zh": {"live": "kokoro:zf_xiaobei"}}}


# ways to make books that everybody has; [presets] in the config file can change them
BOOKS = {"best": {"quality": "best"}, "fast": {"quality": "fast", **{lang: "live" for lang in ("en", *DEFAULT["lang"])}}}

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


def books(cfg: dict | None = None) -> dict[str, dict]:
    """The ways to make books: {name: {"quality": ..., lang: voice}}, without tables that make no sense."""
    own = (cfg or load())["presets"]
    return BOOKS | {k: v for k, v in (own.items() if isinstance(own, dict) else ())
                    if isinstance(v, dict) and all(isinstance(x, str) for x in v.values()) and v.get("quality", "auto") in QUALITIES}


def book(name: str, lang: str = "en") -> tuple[str, str]:
    """(voice, quality) that a book preset uses for a language."""
    cfg = load()
    if name not in books(cfg):
        raise SystemExit(f"r4u: no preset {name!r} ({', '.join(books(cfg))})")
    chosen = books(cfg)[name]
    return label(chosen.get(lang, "studio"), cfg, lang), chosen.get("quality", "auto")


def speed(cfg: dict | None = None) -> float:
    try:
        return min(max(float((cfg or load()).get("speed", 1)), .5), 4.0)
    except (TypeError, ValueError):
        return 1.0


def gpu_limit(cfg: dict | None = None) -> int:
    limit = (cfg or load())["gpu_limit"]
    return limit if type(limit) is int and 10 <= limit <= 100 else 100


def sayings(cfg: dict | None = None) -> dict[str, str]:
    table = (cfg or load())["say"]
    return {k: v for k, v in table.items() if k and isinstance(v, str)} if isinstance(table, dict) else {}


def settings(label: str, cfg: dict) -> dict:
    """What can be changed about this voice: {name: (lowest, highest, normal)}"""
    own = cfg["voices"].get(label, {})
    engine = own.get("engine") or label.partition(":")[0]
    if "multilingual" in (own.get("variant"), label.partition(":")[2]):
        engine += " multilingual"
    lively, clip = {}, preset(label, cfg)
    if clip.startswith("voxcpm:"):
        from . import ui  # slow to load, and the hotkey's voices don't need it
        if any(ui.sample(clip, lang, "lively").exists() for lang in ui.LIVELY):
            lively = {"lively": (0, 1, 1)}
    return TUNE | lively | SETTINGS.get(engine, {})


def fits(name: str, value, allowed: dict) -> bool:
    if name == "mix_with":
        return name in allowed and isinstance(value, str) and re.fullmatch(r"([a-z]{2}_[a-z]+)?", value) is not None
    return name in allowed and type(value) in (int, float) and allowed[name][0] <= value <= allowed[name][1]


def tuned(label: str, cfg: dict) -> dict:
    """What [tune."LABEL"] changes about a voice, without values that make no sense."""
    table = cfg["tune"].get(preset(label, cfg)) if isinstance(cfg["tune"], dict) else None
    allowed = settings(label, cfg)
    return {k: v for k, v in table.items() if fits(k, v, allowed) and v != allowed[k][2]} if isinstance(table, dict) else {}


def skip(cfg: dict | None = None) -> tuple:
    chosen = (cfg or load())["skip"]
    return tuple(chosen) if isinstance(chosen, list) else ()


def voice(name: str, cfg: dict | None = None, lang: str = "en", quality: str | None = None) -> dict:
    """A profile ("live", "studio") or a voice label -> {"engine": ..., options...}. quality: instead of the one in the config."""
    cfg = cfg or load()
    quality = quality or cfg.get("quality", "auto")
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
            if (clip := ui.sample(name, lang, "lively")).exists():
                v |= {"lively_ref": str(clip), "lively_text": ui.LIVELY[lang]}
    elif name in cfg["voices"]:
        v = dict(cfg["voices"][name])
        own = {k: v.pop(k) for k in list(v) if isinstance(v[k], dict)}  # a clip per language
        v |= own.get(lang) or next(iter(own.values()), {})
        if own and v.get("engine") == "pocket":
            v["lang"] = lang  # one model per language, also when the clip is in another one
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
