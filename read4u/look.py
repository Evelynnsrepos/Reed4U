"""r4u look: hover to read. A glass box waits in the screen corner, morphs around the paragraph
under the pointer, reads it on click and follows along. Dragging draws a box and reads what is in it; r4u box
is only that. Screenshot (grim) -> tesseract paragraphs -> a
Quickshell overlay (look.qml), so it works in any wlroots-style Wayland session, MRTHN-SHL and Noctalia
alike. r4u caption: the sentence being read in a strip at the bottom (caption.qml)."""
import csv
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import warnings
from difflib import SequenceMatcher
from pathlib import Path
from statistics import median

from .daemon import state_file

QML = Path(__file__).with_name("look.qml")


def _em(word: list) -> tuple[float, float]:
    """(font size, baseline) of [x, y, w, h, text], from how tall its letters are: "now", "how" and "why" differ."""
    up, down = any(c.isupper() or c.isdigit() or c in "bdfhklt" for c in word[4]), any(c in "gjpqy" for c in word[4])
    em = word[3] / (.54 + .2 * up + .21 * down)
    return em, word[1] + word[3] - .21 * em * down


def _goes_on(para: list[dict], b: dict) -> bool:
    """Is line b the next one of this paragraph? Close below it, the same size, and its first word had no room left
    on the line before."""
    a = para[-1]
    size, step = max(a["size"], b["size"]), b["base"] - a["base"]
    overlap = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    room = max(l["w"] for l in (*para, b)) - a["w"] - b["words"][0][2]
    far = 2.1 if a["w"] > 15 * size else 1.65  # long lines may stand further apart; short ones are more likely a menu
    return (.7 * size < step < far * size and size < 1.3 * min(a["size"], b["size"])
            and overlap > .5 * min(a["w"], b["w"]) and room < 1.5 * size
            and (len(para) < 2 or step < 1.3 * (para[1]["base"] - para[0]["base"])))


def paragraphs(tsv: str, box: list[int] | None = None) -> list[dict]:
    """tesseract TSV -> [{x, y, w, h, text, words: [[x, y, w, h, text, line]]}] per paragraph, in reading
    order (screenshot pixels). With a box: only the words whose middle is in it.
    Tesseract's own paragraphs are made for book pages: on a screen it joins menus and cuts articles up. So only its
    lines are used, cut at wide gaps (columns) and put together again by distance, size and where they wrap."""
    rows = {}
    for row in csv.DictReader(tsv.splitlines(), delimiter="\t", quoting=csv.QUOTE_NONE):
        word = (row.get("text") or "").strip()
        if row.get("level") != "5" or not word or float(row["conf"]) < 30:
            continue
        x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
        if box and not (box[0] <= x + w / 2 <= box[0] + box[2] and box[1] <= y + h / 2 <= box[1] + box[3]):
            continue
        rows.setdefault(tuple(row[k] for k in ("page_num", "block_num", "par_num", "line_num")), []).append([x, y, w, h, word])
    lines = []
    for words in rows.values():
        words.sort(key=lambda w: w[0])
        size, parts = median(_em(w)[0] for w in words), [[]]
        for w in words:
            if not w[4].strip("|[]"):  # the edge of a button or a table
                parts.append([])
                continue
            if parts[-1] and w[0] - parts[-1][-1][0] - parts[-1][-1][2] > 1.1 * size:
                parts.append([])
            parts[-1].append(w)
        for part in filter(None, parts):
            x, y, w, h = _union(part)
            lines.append({"n": len(lines), "x": x, "y": y, "w": w, "h": h, "words": part, "size": median(_em(w)[0] for w in part),
                          "base": median(_em(w)[1] for w in part)})
    paras = []
    for line in sorted(lines, key=lambda l: l["base"]):
        above = [p for p in paras if _goes_on(p, line)]
        if above:
            max(above, key=lambda p: p[-1]["base"]).append(line)
        else:
            paras.append([line])
    out = []
    for p in sorted(paras, key=lambda p: min(l["n"] for l in p)):
        text = ""
        for l in p:
            line = " ".join(w[4] for w in l["words"])
            # "hyphen-" at a line end joins the word back together
            text = text[:-1] + line if text[-2:-1].isalpha() and text.endswith("-") else f"{text} {line}".strip()
        if sum(c.isalpha() for c in text) >= 2:  # icons and stray marks come out as 1-char "words"
            x, y, w, h = _union([[l["x"], l["y"], l["w"], l["h"]] for l in p])
            out.append({"x": x, "y": y, "w": w, "h": h, "text": text, "words": [[*w, n] for n, l in enumerate(p, 1) for w in l["words"]]})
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


def read(paras: list[dict]):
    """Read paragraphs of the screenshot and report what is spoken where: first a line of JSON with them and the
    places, then one for each change."""
    from . import config
    from .cli import follow, request
    from .textprep import language, sentences
    text = "\n\n".join(p["text"] for p in paras)
    say = {"text": text}
    if os.environ.get("R4U_COMIC"):
        from . import comic
        spoken = [s for s, *_ in comic.script(paras, language(text), config.skip(), config.load()["effects"])]
        say = {"chapters": [{"title": "", "text": text, "bubbles": paras}]}
    else:
        spoken = sentences(text, skip=config.skip())
    print(json.dumps({"paras": paras, "places": locate(spoken, paras)}), flush=True)
    if not paras:
        return
    reply = request("say", **say)
    if not reply.get("ok"):
        raise SystemExit("r4u look: " + reply.get("error", "failed"))
    for st in follow():
        if st.get("speaking") and st["n"] != reply["sentences"]:
            return  # something else is being read now
        print(json.dumps({k: st.get(k) for k in ("speaking", "loading", "paused", "i", "word")}), flush=True)
        if not st.get("speaking"):
            return


def _flat(shot: str, out: str, box: list[int] | None) -> tuple[int, int]:
    """Save the screenshot (or a drawn box, with a margin so that a box drawn through a letter doesn't make up a
    word) as dark text on white, and return where its corner was. Tesseract picks one threshold for the whole
    picture and loses a dark window next to a light one, so each tile is compared to its own background."""
    import numpy as np
    import pymupdf
    pic = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.Pixmap(shot))
    grey = np.frombuffer(pic.samples_mv, np.uint8).reshape(pic.height, pic.stride)[:, :pic.width * pic.n:pic.n]
    x = y = 0
    if box:
        x, y = max(0, box[0] - 40), max(0, box[1] - 40)
        grey = grey[y:box[1] + box[3] + 40, x:box[0] + box[2] + 40]
    (h, w), t = grey.shape, 32
    tiles = np.pad(grey, ((0, -h % t), (0, -w % t)), mode="edge").reshape(-(-h // t), t, -(-w // t), t).astype(np.int16)
    back = np.partition(tiles.transpose(0, 2, 1, 3).reshape(tiles.shape[0], tiles.shape[2], -1), t * t // 2)[:, :, t * t // 2]
    # large letters fill whole tiles: where no one shade covers most of a tile, go by the tiles around it
    clear = (abs(tiles - back[:, None, :, None]) < 16).mean(axis=(1, 3)) > .6
    around = np.lib.stride_tricks.sliding_window_view(np.pad(np.where(clear, back, np.nan), 2, constant_values=np.nan), (5, 5))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # nothing clear around it either
        near = np.nanmedian(around, axis=(2, 3))
    back = np.where(clear | np.isnan(near), back, near).astype(np.int16)
    flat = 255 - np.minimum(abs(tiles - back[:, None, :, None]) * 2, 255).reshape(tiles.shape[0] * t, -1)[:h, :w]
    pymupdf.Pixmap(pymupdf.csGRAY, w, h, flat.astype(np.uint8).tobytes(), False).save(out)
    return x, y


def _legible(paras: list[dict]) -> int:
    """How many letters are in words, not in scraps."""
    return sum(len(w) for p in paras for w in re.findall(r"\w{3,}", p["text"]))


def ocr(shot: str, box: list[int] | None = None, both: bool = False) -> list[dict]:
    """The paragraphs on the screenshot, or in a drawn box: only that part goes to tesseract, which is faster.
    both: also try the picture as it is and take what reads better. The frame around a game's dialogue can cut
    into the letters when the picture is flattened."""
    from .documents import ocr_langs
    langs = ocr_langs()
    flat = shot + (".box.png" if box else ".flat.png")
    try:
        dx, dy = _flat(shot, flat, box)
        for psm in ("3", "11"):  # page layout first; a game or video scene has none, so look for loose text there
            tries = []
            for picture in (shot, flat) if both else (flat,):
                tsv = subprocess.run(["tesseract", picture, "-", "-l", langs, "--psm", psm, "tsv"],
                                     capture_output=True, text=True, check=True,
                                     # one thread is as fast, and several at once would slow each other down badly
                                     env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout
                tries.append(paragraphs(tsv, box and [box[0] - dx, box[1] - dy, *box[2:]]))
            if found := max(tries, key=_legible):
                break
    finally:
        Path(flat).unlink(missing_ok=True)
    for p in found:
        p["x"], p["y"] = p["x"] + dx, p["y"] + dy
        p["words"] = [[w[0] + dx, w[1] + dy, *w[2:]] for w in p["words"]]
    return found


def _look(shot: str, box: list[int] | None = None) -> list[dict]:
    if not os.environ.get("R4U_COMIC"):
        return ocr(shot, box)
    from . import comic, config
    a = comic.picture(shot)
    x, y, w, h = box or (0, 0, a.shape[1], a.shape[0])
    a = a[y:y + h, x:x + w].copy()
    right = {"left": False, "right": True}.get(config.load()["comic_order"])
    return [{**b, "x": b["x"] + x, "y": b["y"] + y, "words": [[wx + x, wy + y, *rest] for wx, wy, *rest in b["words"]]}
            for b in comic.page(a, right)]


def _quickshell() -> str | None:
    return shutil.which("qs") or shutil.which("quickshell")


def available() -> bool:
    return bool(os.environ.get("WAYLAND_DISPLAY") and _quickshell())


def _env() -> dict:
    """What the QML needs to know: the theme and the reading settings."""
    from . import config, themes
    t, cfg = themes.resolve(), config.load()
    family = lambda f: f.split(",")[0].strip(" '\"")  # QML takes one family
    # marks on the text use the light theme's accent: a mid tone that shows on white pages and dark ones
    look = {**t["dark"], "mark": t["light"]["accent"], "radius": t["radius"], "font": family(t["font"]), "focus": cfg["focus"] is True,
            "size": cfg["text_size"] if type(cfg["text_size"]) is int else 26, "captionFont": family(str(cfg["font"]))}
    return dict(os.environ, R4U_THEME=json.dumps(look))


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


def caption(args: list[str]):
    """--wait [NOTE]: a hotkey was just pressed, so show that until the voice starts (or the note, for a moment)."""
    from . import config
    if not available():
        raise SystemExit("r4u caption: needs quickshell and a Wayland session")
    pidfile = state_file().with_name("caption.pid")
    if not _running(pidfile):
        wait = {"R4U_WAIT": "1", "R4U_NOTE": "".join(args[1:2]), "R4U_BRIEF": "" if config.load()["caption"] else "1"}
        _show(QML.with_name("caption.qml"), {**_env(), **(wait if args[:1] == ["--wait"] else {})}, pidfile)


def main(args: list[str]):
    if args[:1] in (["--ocr"], ["--read-box"]):  # another box was drawn: take tesseract along
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    if args[:1] == ["--ocr"]:
        found = json.dumps(_look(args[1]), ensure_ascii=False)
        Path(args[1] + ".json").write_text(found, encoding="utf-8")
        print(found)
        return
    if args[:1] == ["--read"]:
        hit = int(args[2])
        return read(json.loads(Path(args[1] + ".json").read_text(encoding="utf-8"))[hit:None if "--on" in args else hit + 1])
    if args[:1] == ["--read-box"]:
        return read(_look(args[1], [int(n) for n in args[2:6]]))
    qs = _quickshell()
    for need, name in ((shutil.which("grim"), "grim"), (shutil.which("tesseract"), "tesseract"), (qs, "quickshell")):
        if not need:
            raise SystemExit(f"r4u look: needs {name} (on NixOS the Read4U flake brings grim and tesseract)")
    pidfile = state_file().with_name("look.pid")
    if pid := _running(pidfile):  # the hotkey again closes it
        os.kill(pid, signal.SIGTERM)
        return
    # a folder only this user can open; it takes along what a reader that was cut off left behind
    with tempfile.TemporaryDirectory(prefix="r4u-look-", dir=os.environ.get("XDG_RUNTIME_DIR"), ignore_cleanup_errors=True) as shots:
        _show(QML, {**_env(), "R4U_SHOT": shots, "R4U_BOX": "1" if {"--box", "--watch"} & {*args} else "",
                    "R4U_COMIC": "1" if "--comic" in args else "", "R4U_WATCH": "1" if "--watch" in args else ""}, pidfile)
