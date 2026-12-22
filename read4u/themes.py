"""How Read4U looks: the settings window and the hover-to-read glass. `theme` in config.toml:

    theme = "material"          # Material You, light or dark with the system (default)
    theme = "marathon"          # flat black, one loud color, square corners: MRTHN-SHL's look
    theme = "custom"            # your own ~/.config/read4u/theme.toml (keys as in THEMES; missing ones: material)
    theme = "follow-mrthn"      # MRTHN-SHL's live colors
    theme = "follow-noctalia"   # Noctalia's live colors

Every theme resolves to {"dark": {KEYS...}, "light": {KEYS...}, "radius", "control", "font", "upper"}."""
import os
import re
import tomllib
from pathlib import Path

from . import config

KEYS = ("bg", "card", "text", "line", "dim", "accent", "on", "bad")
NAMES = ("material", "marathon", "custom", "follow-mrthn", "follow-noctalia")
THEMES = {
    "material": {  # Material 3 baseline tokens: surface, surface container, on surface, outline...
        "dark": {"bg": "#141218", "card": "#211F26", "text": "#E6E0E9", "line": "#49454F", "dim": "#CAC4D0",
                 "accent": "#D0BCFF", "on": "#381E72", "bad": "#F2B8B5"},
        "light": {"bg": "#FEF7FF", "card": "#F3EDF7", "text": "#1D1B20", "line": "#CAC4D0", "dim": "#49454F",
                  "accent": "#6750A4", "on": "#FFFFFF", "bad": "#B3261E"},
        "radius": 24, "control": 20, "font": "'Google Sans', Roboto, system-ui, sans-serif", "upper": False,
    },
    "marathon": {
        "dark": {"bg": "#050507", "card": "#0D0D11", "text": "#F2F2EE", "line": "#7FD400", "dim": "#A3A39C",
                 "accent": "#7FD400", "on": "#050507", "bad": "#FF2A1F"},
        "radius": 0, "control": 0, "font": "Archivo, 'Space Grotesk', 'Helvetica Neue', system-ui, sans-serif", "upper": True,
    },
}
HEX = re.compile(r"#[0-9a-fA-F]{6}")  # no alpha: CSS and QML put it at opposite ends


def _home(*parts) -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"), *parts)


def _colors(d: dict) -> dict:
    """Only real #rrggbb colors get through: these values end up in CSS and QML."""
    return {k: v for k, v in d.items() if k in KEYS and isinstance(v, str) and HEX.fullmatch(v)}


def _mix(a: str, b: str, t: float) -> str:
    """#rrggbb between a and b (t=0: a)."""
    x, y = (int(a[i:i + 2], 16) for i in (1, 3, 5)), (int(b[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(p + (q - p) * t):02X}" for p, q in zip(x, y))


GTK = {"window_bg_color": "bg", "card_bg_color": "card", "window_fg_color": "text", "accent_bg_color": "accent",
       "accent_fg_color": "on", "error_bg_color": "bad"}


def _gtk(path: Path, base: str) -> dict | None:
    """A shell's live colors from the GTK 4 stylesheet it writes on every change (`@define-color name #hex;`)."""
    try:
        css = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    found = {GTK[k]: v for k, v in re.findall(r"@define-color\s+(\w+)\s+(#[0-9a-fA-F]{6})\b", css) if k in GTK}
    if "bg" not in found or "accent" not in found:
        return None
    colors = {**THEMES[base]["dark"], **found}
    colors["line"] = _mix(colors["bg"], colors["accent"], .45)
    colors["dim"] = _mix(colors["text"], colors["bg"], .3)
    return {"dark": colors} | {k: THEMES[base][k] for k in ("radius", "control", "font", "upper")}


def _custom() -> dict | None:
    try:
        t = tomllib.loads((config.path().parent / "theme.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None
    out = {"dark": _colors(t.get("dark", {})), "light": _colors(t.get("light", {}))}
    if isinstance(t.get("radius"), int):
        out["radius"] = out["control"] = max(0, min(t["radius"], 40))
    if isinstance(t.get("font"), str) and re.fullmatch(r"[\w\s,'\"-]{1,120}", t["font"]):
        out["font"] = t["font"]
    if isinstance(t.get("upper"), bool):
        out["upper"] = t["upper"]
    return out


def resolve(name: str | None = None) -> dict:
    """The theme as config.toml names it, complete: unknown names, missing files and missing keys fall back to material."""
    name = name or str(config.load().get("theme", "material"))
    got = {"marathon": lambda: THEMES["marathon"], "custom": _custom,
           # both shells keep these up to date (MRTHN-SHL with "appTheme": true, Noctalia with its gtk4 template)
           "follow-mrthn": lambda: _gtk(_home("mrthn-shl", "theme", "gtk4.css"), "marathon") or THEMES["marathon"],
           "follow-noctalia": lambda: _gtk(_home("gtk-4.0", "noctalia.css"), "material"),
           }.get(name, lambda: THEMES["material"])() or THEMES["material"]
    base = THEMES["material"]
    dark = {**base["dark"], **got.get("dark", {})}
    light = {**base["light"], **got["light"]} if got.get("light") else dark  # a dark-only theme stays dark
    return {"name": name if name in NAMES else "material", "dark": dark, "light": light,
            **{k: got.get(k, base[k]) for k in ("radius", "control", "font", "upper")}}
