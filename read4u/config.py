"""~/.config/read4u/config.toml (Windows: %APPDATA%\\read4u\\config.toml). Example:

    live = "kokoro"          # hotkey and shell: must start fast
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

DEFAULT = {"live": "kokoro", "voices": {"kokoro": {"engine": "kokoro"}, "voxcpm": {"engine": "voxcpm"}},
           "lang": {"de": {"live": "voxcpm", "studio": "voxcpm"}}}


def path() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "read4u" / "config.toml"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "read4u" / "config.toml"


def load() -> dict:
    p = path()
    cfg = tomllib.loads(p.read_text()) if p.exists() else {}
    langs = {k: {**DEFAULT["lang"].get(k, {}), **v} for k, v in {**DEFAULT["lang"], **cfg.get("lang", {})}.items()}
    return {**DEFAULT, **cfg, "voices": {**DEFAULT["voices"], **cfg.get("voices", {})}, "lang": langs}


def voice(name: str, cfg: dict | None = None, lang: str = "en") -> dict:
    """A profile ("live", "studio") or a voice label -> {"engine": ..., options...}.
    For a profile, [lang.<lang>] in the config picks the voice for that language."""
    cfg = cfg or load()
    engine, _, value = name.partition(":")  # shortcut for trying voices: "kokoro:bf_emma", "voxcpm:a calm narrator"
    if value:
        return {"engine": engine, {"kokoro": "voice", "voxcpm": "style", "chatterbox": "variant"}.get(engine, "voice"): value}
    label = name
    if name in ("live", "studio"):
        per_lang = cfg["lang"].get(lang, {})
        label = per_lang.get(name) or per_lang.get("live") or cfg.get(name)
    if name == "studio" and not label:
        label = cfg["live"]  # no studio voice yet: use the live one
    if label not in cfg["voices"]:
        raise SystemExit(f"r4u: no voice {label!r} in {path()}")
    return dict(cfg["voices"][label])
