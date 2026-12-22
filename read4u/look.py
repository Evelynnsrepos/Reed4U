"""r4u look: hover to read. A glass box waits in the screen corner, morphs around the paragraph
under the pointer and reads it on click. Screenshot (grim) -> tesseract paragraphs -> a Quickshell
overlay (look.qml), so it works in any wlroots-style Wayland session, MRTHN-SHL and Noctalia alike."""
import csv
import json
import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

from .daemon import state_file

QML = Path(__file__).with_name("look.qml")


def paragraphs(tsv: str) -> list[dict]:
    """tesseract TSV -> [{x, y, w, h, text}] per paragraph, in reading order (screenshot pixels)."""
    paras = {}
    for row in csv.DictReader(tsv.splitlines(), delimiter="\t", quoting=csv.QUOTE_NONE):
        word = (row.get("text") or "").strip()
        if row.get("level") != "5" or not word or float(row["conf"]) < 30:
            continue
        x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
        p = paras.setdefault((row["page_num"], row["block_num"], row["par_num"]),
                             {"x": x, "y": y, "r": x + w, "b": y + h, "lines": {}})
        p["x"], p["y"], p["r"], p["b"] = min(p["x"], x), min(p["y"], y), max(p["r"], x + w), max(p["b"], y + h)
        p["lines"].setdefault(row["line_num"], []).append(word)
    out = []
    for p in paras.values():
        text = ""
        for words in p["lines"].values():
            line = " ".join(words)
            # "hyphen-" at a line end joins the word back together
            text = text[:-1] + line if text[-2:-1].isalpha() and text.endswith("-") else f"{text} {line}".strip()
        if sum(c.isalpha() for c in text) >= 2:  # icons and stray marks come out as 1-char "words"
            out.append({"x": p["x"], "y": p["y"], "w": p["r"] - p["x"], "h": p["b"] - p["y"], "text": text})
    return out


def ocr(image: str) -> list[dict]:
    have = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout.split()
    # German first: with eng first, capital umlauts (Ü, Ä) come out bare; English reads the same either way
    langs = "+".join(l for l in ("deu", "eng") if l in have) or "eng"
    for psm in ("3", "11"):  # page layout first; a game or video scene has none, so look for loose text there
        tsv = subprocess.run(["tesseract", image, "-", "-l", langs, "--psm", psm, "tsv"],
                             capture_output=True, text=True, check=True).stdout
        if found := paragraphs(tsv):
            break
    return found


def _focused_output() -> str | None:
    try:
        out = subprocess.run(["niri", "msg", "-j", "focused-output"], capture_output=True, text=True, timeout=3)
        return json.loads(out.stdout)["name"]
    except Exception:  # shortcut: other compositors capture the whole layout; right on one monitor, add hyprctl/swaymsg if asked
        return None


def main(args: list[str]):
    if args[:1] == ["--ocr"]:
        print(json.dumps(ocr(args[1]), ensure_ascii=False))
        return
    qs = shutil.which("qs") or shutil.which("quickshell")
    for need, name in ((shutil.which("grim"), "grim"), (shutil.which("tesseract"), "tesseract"), (qs, "quickshell")):
        if not need:
            raise SystemExit(f"r4u look: needs {name} (on NixOS the Read4U flake brings grim and tesseract)")
    pidfile = state_file().with_name("look.pid")
    try:  # the hotkey again closes it
        os.kill(int(pidfile.read_text()), signal.SIGTERM)
        pidfile.unlink(missing_ok=True)
        return
    except (OSError, ValueError):
        pass
    output = _focused_output()
    fd, shot = tempfile.mkstemp(prefix="r4u-look-", suffix=".png", dir=os.environ.get("XDG_RUNTIME_DIR"))
    os.close(fd)
    try:
        subprocess.run(["grim"] + (["-o", output] if output else []) + [shot], check=True)
        from . import themes
        t = themes.resolve()
        env = dict(os.environ, R4U_SHOT=shot, R4U_OUTPUT=output or "",
                   R4U_THEME=json.dumps({**t["dark"], "radius": t["radius"], "font": t["font"].split(",")[0].strip(" '\"")}))  # QML takes one family
        p = subprocess.Popen([qs, "-p", str(QML)], env=env)
        pidfile.parent.mkdir(parents=True, exist_ok=True)
        pidfile.write_text(str(p.pid))
        p.wait()
    finally:
        pidfile.unlink(missing_ok=True)
        os.unlink(shot)
