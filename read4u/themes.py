"""How Read4U looks: the settings window and the hover-to-read glass. `theme` in config.toml:

    theme = "system"            # the colors of your desktop, GTK or Qt; on Windows light or dark (default)
    theme = "material"          # Material You, light or dark with the system
    theme = "marathon"          # flat black, one loud color, square corners: MRTHN-SHL's look
    theme = "custom"            # your own ~/.config/read4u/theme.toml (keys as in THEMES; missing ones: material)
    theme = "follow-mrthn"      # MRTHN-SHL's live colors
    theme = "follow-noctalia"   # Noctalia's live colors

Every theme resolves to {"dark": {KEYS...}, "light": {KEYS...}, "radius", "control", "font", "upper"}."""
import configparser
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from urllib.parse import unquote

from . import config

KEYS = ("bg", "card", "text", "line", "dim", "accent", "on", "bad")
NAMES = ("system", "material", "marathon", "custom", "follow-mrthn", "follow-noctalia")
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
    # a Flatpak has a config folder of its own; the desktop's is the one meant here
    var = "HOST_XDG_CONFIG_HOME" if Path("/.flatpak-info").exists() else "XDG_CONFIG_HOME"
    return Path(os.environ.get(var) or Path.home() / ".config", *parts)


def _colors(d: dict) -> dict:
    """Only real #rrggbb colors get through: these values end up in CSS and QML."""
    return {k: v for k, v in d.items() if k in KEYS and isinstance(v, str) and HEX.fullmatch(v)}


def _mix(a: str, b: str, t: float) -> str:
    """#rrggbb between a and b (t=0: a)."""
    x, y = (int(a[i:i + 2], 16) for i in (1, 3, 5)), (int(b[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(p + (q - p) * t):02X}" for p, q in zip(x, y))


# GTK color name -> ours. The older names (GTK 3 themes) come first, so that the newer ones win
GTK = {"theme_bg_color": "bg", "theme_base_color": "card", "theme_fg_color": "text", "theme_selected_bg_color": "accent",
       "theme_selected_fg_color": "on", "error_color": "bad",
       "window_bg_color": "bg", "card_bg_color": "card", "window_fg_color": "text", "accent_bg_color": "accent",
       "accent_fg_color": "on", "error_bg_color": "bad"}
ADWAITA = {"dark": {"bg": "#222226", "card": "#343437", "text": "#FFFFFF", "bad": "#FF938C"},  # GTK's own look
           "light": {"bg": "#FAFAFB", "card": "#FFFFFF", "text": "#333338", "bad": "#C30000"}}
ACCENTS = {"blue": "#3584E4", "teal": "#2190A4", "green": "#3A944A", "yellow": "#C88800", "orange": "#ED5B00",
           "red": "#E62D42", "pink": "#D56199", "purple": "#9141AC", "slate": "#6F8396"}


def _css(path: Path, depth: int = 0) -> str:
    """A stylesheet with the ones it imports in front, as GTK reads them: later colors win."""
    try:
        css = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8", errors="replace"), flags=re.S)
    except OSError:
        return ""
    names = re.findall(r"""@import\s+(?:url\()?\s*["']?([^"')\s;]+)""", css) if depth < 5 else []
    return "\n".join([*(_css(path.parent / unquote(n.removeprefix("file://")), depth + 1) for n in names), css])


def _gtk(path: Path) -> dict | None:
    """The colors a GTK stylesheet names: `@define-color name #hex;`, `--name: #hex;` or another name instead of #hex."""
    named = {k.replace("-", "_"): v.replace("-", "_") for k, v in re.findall(
        r"(?:@define-color\s+|--)([\w-]+)[\s:]\s*(#[0-9a-fA-F]{6}\b|@\w+|var\(--[\w-]+)", _css(path))}
    found = {}
    for name, key in GTK.items():
        v = named.get(name, "")
        for _ in range(5):
            v = named.get(v.removeprefix("@").removeprefix("var(__"), "") if v[:1] in ("@", "v") else v
        if HEX.fullmatch(v):
            found[key] = v
    return found if "bg" in found and "accent" in found else None


def _dark(color: str) -> bool:
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return .299 * r + .587 * g + .114 * b < 128


def _full(found: dict) -> dict:
    """A system palette with the colors it doesn't name worked out from those it does."""
    bg, accent = found["bg"], found["accent"]
    base = ADWAITA["dark" if _dark(bg) else "light"]
    c = {"text": base["text"], "bad": base["bad"], "on": "#FFFFFF" if _dark(accent) else "#000000", **found}
    return {"card": _mix(bg, c["text"], .07), "line": _mix(bg, c["text"], .2), "dim": _mix(c["text"], bg, .3), **c}


def _follow(path: Path, base: str) -> dict | None:
    """A shell's live colors from the GTK 4 stylesheet it writes on every change."""
    found = _gtk(path)
    if not found:
        return None
    colors = {**THEMES[base]["dark"], **found}
    colors["line"] = _mix(colors["bg"], colors["accent"], .45)
    colors["dim"] = _mix(colors["text"], colors["bg"], .3)
    return {"dark": colors} | {k: THEMES[base][k] for k in ("radius", "control", "font", "upper")}


def _setting(key: str) -> str:
    try:
        return subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", key],
                              capture_output=True, text=True, timeout=2).stdout.strip().strip("'")
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _data(*parts) -> list[Path]:
    dirs = [os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share",
            *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")]
    return [Path(d, *parts) for d in dirs if d]


def _system_gtk() -> dict | None:
    """What GTK apps look like: the user's own colors, else the chosen theme's, else GTK's standard look."""
    for version in ("gtk-4.0", "gtk-3.0"):
        if found := _gtk(_home(version, "gtk.css")):
            return {"dark": _full(found)}
    name = _setting("gtk-theme")
    if not name:
        return None  # no GTK here
    if re.fullmatch(r"[\w .+-]+", name):
        for folder in (Path.home() / ".themes" / name, *_data("themes", name)):
            for version in ("gtk-4.0", "gtk-3.0"):
                if light := _gtk(folder / version / "gtk.css"):
                    return {"light": _full(light), "dark": _full(_gtk(folder / version / "gtk-dark.css") or light)}
    accent = ACCENTS.get(_setting("accent-color"), ACCENTS["blue"])
    return {k: _full({**v, "accent": accent, "on": "#FFFFFF"}) for k, v in ADWAITA.items()}


def _ini(path) -> configparser.ConfigParser:
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        ini.read(path, encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError):
        pass
    return ini


def _kde() -> dict | None:
    """KDE's colors, which other desktops' tools write too."""
    ini = _ini(_home("kdeglobals"))
    if "Colors:Window" not in ini and re.fullmatch(r"[\w .+-]+", name := ini.get("General", "ColorScheme", fallback="")):
        ini = _ini(_data("color-schemes", name + ".colors"))
    found = {}
    for key, group, name in (("bg", "Window", "BackgroundNormal"), ("card", "View", "BackgroundNormal"), ("text", "Window", "ForegroundNormal"),
                             ("accent", "Selection", "BackgroundNormal"), ("on", "Selection", "ForegroundNormal"), ("bad", "Window", "ForegroundNegative")):
        rgb = re.findall(r"\d+", ini.get("Colors:" + group, name, fallback=""))[:3]
        if len(rgb) == 3 and all(int(n) < 256 for n in rgb):
            found[key] = "#" + "".join(f"{int(n):02X}" for n in rgb)
    return {"dark": _full(found)} if "bg" in found and "accent" in found else None


def _qtct() -> dict | None:
    """The palette chosen in qt6ct or qt5ct, the Qt settings tools for other desktops."""
    for tool in ("qt6ct", "qt5ct"):
        chosen = _ini(_home(tool, tool + ".conf"))
        if chosen.get("Appearance", "custom_palette", fallback="") == "true":
            scheme = _ini(Path(chosen.get("Appearance", "color_scheme_path", fallback="")).expanduser())
            colors = ["#" + c.strip()[-6:] for c in scheme.get("ColorScheme", "active_colors", fallback="").split(",")]
            found = {k: colors[i] for k, i in {"text": 0, "card": 9, "bg": 10, "accent": 12, "on": 13}.items()
                     if i < len(colors) and HEX.fullmatch(colors[i])}
            if "bg" in found and "accent" in found:
                return {"dark": _full(found)}
    return None


def _system() -> dict | None:
    """The desktop's own colors: Qt's on KDE and LXQt, else GTK's, and the other one where the first has none."""
    if sys.platform != "linux":
        return None  # material, light or dark with the system
    qt = [_qtct, _kde] if os.environ.get("QT_QPA_PLATFORMTHEME", "") in ("qt5ct", "qt6ct") else [_kde, _qtct]
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    order = [*qt, _system_gtk] if "kde" in desktop or "lxqt" in desktop else [_system_gtk, *qt]
    got = next(filter(None, (find() for find in order)), None)
    return got and {**got, "radius": 12, "control": 8, "font": "system-ui, sans-serif"}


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
    name = name or str(config.load().get("theme", "system"))
    got = {"system": _system, "marathon": lambda: THEMES["marathon"], "custom": _custom,
           # both shells keep these up to date (MRTHN-SHL with "appTheme": true, Noctalia with its gtk4 template)
           "follow-mrthn": lambda: _follow(_home("mrthn-shl", "theme", "gtk4.css"), "marathon") or THEMES["marathon"],
           "follow-noctalia": lambda: _follow(_home("gtk-4.0", "noctalia.css"), "material"),
           }.get(name, lambda: THEMES["material"])() or THEMES["material"]
    base = THEMES["material"]
    dark = {**base["dark"], **got.get("dark", {})}
    light = {**base["light"], **got["light"]} if got.get("light") else dark  # a dark-only theme stays dark
    return {"name": name if name in NAMES else "material", "dark": dark, "light": light,
            **{k: got.get(k, base[k]) for k in ("radius", "control", "font", "upper")}}
