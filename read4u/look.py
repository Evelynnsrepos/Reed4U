"""r4u look: hover to read. A glass box waits in the screen corner, morphs around the paragraph
under the pointer, reads it on click and follows along. Screenshot (grim) -> tesseract paragraphs -> a
Quickshell overlay (look.qml), so it works in any wlroots-style Wayland session, MRTHN-SHL and Noctalia
alike. r4u caption: the sentence being read in a strip at the bottom (caption.qml)."""
import csv
import json
import os
import shutil
import signal
import subprocess
import tempfile
from difflib import SequenceMatcher
from pathlib import Path

from .daemon import state_file

QML = Path(__file__).with_name("look.qml")


def paragraphs(tsv: str) -> list[dict]:
    """tesseract TSV -> [{x, y, w, h, text, words: [[x, y, w, h, text, line]]}] per paragraph, in reading
    order (screenshot pixels)."""
    paras = {}
    for row in csv.DictReader(tsv.splitlines(), delimiter="\t", quoting=csv.QUOTE_NONE):
        word = (row.get("text") or "").strip()
        if row.get("level") != "5" or not word or float(row["conf"]) < 30:
            continue
        x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
        p = paras.setdefault((row["page_num"], row["block_num"], row["par_num"]),
                             {"x": x, "y": y, "r": x + w, "b": y + h, "lines": {}, "words": []})
        p["words"].append([x, y, w, h, word, int(row["line_num"])])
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
            out.append({"x": p["x"], "y": p["y"], "w": p["r"] - p["x"], "h": p["b"] - p["y"], "text": text,
                        "words": p["words"]})
    return out


def _union(boxes) -> list[int]:
    x, y = min(b[0] for b in boxes), min(b[1] for b in boxes)
    return [x, y, max(b[0] + b[2] for b in boxes) - x, max(b[1] + b[3] for b in boxes) - y]


def locate(spoken: list[str], paras: list[dict]) -> list[dict]:
    """Where each spoken sentence is on the screen: {para, lines: [box], words: [box per spoken word]}.
    What is spoken differs from what is shown ("e.g." is read "for example"), so the words are aligned."""
    shown = [(n, *w) for n, p in enumerate(paras) for w in p["words"]]
    said = [(n, w) for n, s in enumerate(spoken) for w in s.split()]
    if not shown:
        return []

    def plain(w):
        return "".join(c for c in w.lower() if c.isalnum())
    at = []  # for each spoken word, the shown words it stands for
    for _, i1, i2, j1, j2 in SequenceMatcher(None, [plain(w[5]) for w in shown], [plain(w) for _, w in said],
                                             autojunk=False).get_opcodes():
        for j in range(j2 - j1):  # shares the shown words out; none shown: stay on the one before
            a, b = i1 + j * (i2 - i1) // (j2 - j1), i1 + (j + 1) * (i2 - i1) // (j2 - j1)
            at.append(shown[a:max(a + 1, b)] or shown[-1:] if i2 > i1 else [shown[max(i1 - 1, 0)]])
    out = [{"para": 0, "lines": {}, "words": []} for _ in spoken]
    for (n, _), words in zip(said, at):
        out[n]["words"].append(_union([w[1:5] for w in words if w[6] == words[0][6] and w[0] == words[0][0]]))
        for w in words:
            out[n]["lines"].setdefault((w[0], w[6]), []).append(w[1:5])
    for s in out:
        s["para"] = min((k[0] for k in s["lines"]), default=0)
        s["lines"] = [_union(boxes) for boxes in s["lines"].values()]
    return out


def read(shot: str, hit: int, on: bool):
    """Read a paragraph of the last OCR (or everything from it on) and report what is spoken where: first
    a line of JSON with the places, then one for each change."""
    from .cli import follow, request
    from .textprep import sentences
    paras = json.loads(Path(shot + ".json").read_text(encoding="utf-8"))[hit:None if on else hit + 1]
    text = "\n\n".join(p["text"] for p in paras)
    print(json.dumps({"places": locate(sentences(text), paras)}), flush=True)
    reply = request("say", text=text)
    if not reply.get("ok"):
        raise SystemExit("r4u look: " + reply.get("error", "failed"))
    for st in follow():
        if st.get("speaking") and st["n"] != reply["sentences"]:
            return  # something else is being read now
        print(json.dumps({k: st.get(k) for k in ("speaking", "paused", "i", "word")}), flush=True)
        if not st.get("speaking"):
            return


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


def _quickshell() -> str | None:
    return shutil.which("qs") or shutil.which("quickshell")


def available() -> bool:
    return bool(os.environ.get("WAYLAND_DISPLAY") and _quickshell())


def _env(output: str | None) -> dict:
    """What the QML needs to know: the monitor, the theme and the reading settings."""
    from . import config, themes
    t, cfg = themes.resolve(), config.load()
    family = lambda f: f.split(",")[0].strip(" '\"")  # QML takes one family
    # marks on the text use the light theme's accent: a mid tone that shows on white pages and dark ones
    look = {**t["dark"], "mark": t["light"]["accent"], "radius": t["radius"], "font": family(t["font"]), "focus": cfg["focus"] is True,
            "size": cfg["text_size"] if type(cfg["text_size"]) is int else 26, "captionFont": family(str(cfg["font"]))}
    return dict(os.environ, R4U_OUTPUT=output or "", R4U_THEME=json.dumps(look))


def _running(pidfile: Path) -> int | None:
    try:
        pid = int(pidfile.read_text())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def _show(qml: Path, env: dict, pidfile: Path):
    p = subprocess.Popen([_quickshell(), "-p", str(qml)], env=env)
    pidfile.parent.mkdir(parents=True, exist_ok=True)
    pidfile.write_text(str(p.pid))
    try:
        p.wait()
    finally:
        pidfile.unlink(missing_ok=True)


def caption():
    if not available():
        raise SystemExit("r4u caption: needs quickshell and a Wayland session")
    pidfile = state_file().with_name("caption.pid")
    if not _running(pidfile):
        _show(QML.with_name("caption.qml"), _env(_focused_output()), pidfile)


def main(args: list[str]):
    if args[:1] == ["--ocr"]:
        found = json.dumps(ocr(args[1]), ensure_ascii=False)
        Path(args[1] + ".json").write_text(found, encoding="utf-8")
        print(found)
        return
    if args[:1] == ["--read"]:
        return read(args[1], int(args[2]), "--on" in args)
    qs = _quickshell()
    for need, name in ((shutil.which("grim"), "grim"), (shutil.which("tesseract"), "tesseract"), (qs, "quickshell")):
        if not need:
            raise SystemExit(f"r4u look: needs {name} (on NixOS the Read4U flake brings grim and tesseract)")
    pidfile = state_file().with_name("look.pid")
    if pid := _running(pidfile):  # the hotkey again closes it
        os.kill(pid, signal.SIGTERM)
        return
    output = _focused_output()
    fd, shot = tempfile.mkstemp(prefix="r4u-look-", suffix=".png", dir=os.environ.get("XDG_RUNTIME_DIR"))
    os.close(fd)
    try:
        subprocess.run(["grim"] + (["-o", output] if output else []) + [shot], check=True)
        _show(QML, {**_env(output), "R4U_SHOT": shot}, pidfile)
    finally:
        for f in (shot, shot + ".json"):
            Path(f).unlink(missing_ok=True)
