"""Comics and manga: finds the speech bubbles on a page, puts them in reading order and says how each one sounds.

Three small networks do the looking, on the processor, in about a second per page: one finds bubbles and text
(ogkalu/comic-text-and-bubble-detector, Apache 2.0), two find and read the lines (PP-OCRv6, Apache 2.0).
Tesseract is made for print and gets hand lettering wrong. About 45 MB, downloaded with the first comic."""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from statistics import median

import numpy as np

MODELS = {"bubbles": ("ogkalu/comic-text-and-bubble-detector", "detector-v4-s_int8.onnx", "16e8a622f91fabc6b5b65c96d32d1183f8843546"),
          "lines": ("PaddlePaddle/PP-OCRv6_small_det_onnx", "inference.onnx", "28fe5895c24fd108c19eb3e8479f4ab385fbfc62"),
          "letters": ("PaddlePaddle/PP-OCRv6_small_rec_onnx", "inference.onnx", "b8f84f0b80c529de40b4fbb3544b84fa7233a513")}
ARCHIVES, PICTURES = (".cbz", ".cbr", ".cb7", ".cbt"), (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")
VERSION = 1  # raise it when pages come out differently, so kept ones are looked at again
ORDERS = ("auto", "left", "right")
SMALL, RIM = 700, .025  # looking for gutters: pixels of the longer side, how much of the edge to leave out
# how close to the paper's color a gutter is, and how much of it may be dirty: old color prints are the dirtiest
GAP, WIDER = .2, .2
CLEAN, DIRTY = (40, .015), (55, .05)
# the ways to cut, first the likeliest: how much the gutter falls on its way across, and whether it parts rows
CUTS = [(slant, rows) for some in ((0, .01, -.01, .02, -.02), (.035, -.035, .06, -.06, .1, -.1, .15, -.15)) for rows in (True, False) for slant in some]
BUBBLE, IN_BUBBLE, LOOSE = 0, 1, 2  # what the first network tells apart


def _file(what: str) -> str:
    from huggingface_hub import hf_hub_download
    from huggingface_hub.errors import LocalEntryNotFoundError
    repo, name, revision = MODELS[what]
    try:
        return hf_hub_download(repo, name, revision=revision)
    except LocalEntryNotFoundError:
        raise SystemExit("r4u: reading comics needs a small download the first time (45 MB). Connect to the internet and try again") from None


@lru_cache
def _network(what: str):
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.log_severity_level = 3  # it warns about each leftover of the export
    options.intra_op_num_threads = 2
    return onnxruntime.InferenceSession(_file(what), options, providers=["CPUExecutionProvider"])


@lru_cache
def _letters() -> list[str]:
    import yaml
    from huggingface_hub import hf_hub_download
    repo, _, revision = MODELS["letters"]
    text = Path(hf_hub_download(repo, "inference.yml", revision=revision)).read_text(encoding="utf-8")
    return ["", *map(str, yaml.safe_load(text)["PostProcess"]["character_dict"]), " "]


def picture(data) -> np.ndarray:
    """A picture file (a path or its bytes) or a page's pixmap as height x width x RGB."""
    import pymupdf
    pic = data if isinstance(data, pymupdf.Pixmap) else pymupdf.Pixmap(data)
    if pic.colorspace is None or pic.colorspace.n != 3:
        pic = pymupdf.Pixmap(pymupdf.csRGB, pic)
    if pic.alpha:
        pic = pymupdf.Pixmap(pic, 0)
    return np.frombuffer(pic.samples, np.uint8).reshape(pic.height, pic.stride)[:, :pic.width * 3].reshape(pic.height, pic.width, 3)


def _resized(a: np.ndarray, w: int, h: int) -> np.ndarray:
    import pymupdf
    pic = pymupdf.Pixmap(pymupdf.Pixmap(pymupdf.csRGB, a.shape[1], a.shape[0], a.tobytes(), False), w, h, None)
    return np.frombuffer(pic.samples, np.uint8).reshape(h, w, 3)


def _tiles(w: int, h: int) -> list[tuple[int, int]]:
    """(left, right): the network looks at squares of 640 pixels, so two pages side by side or a wide screen go in
    pieces that overlap by a third, or the bubbles come out too small."""
    if w <= 1.2 * h:
        return [(0, w)]
    side = min(h, w)
    many = -(-(w - side) * 3 // (side * 2)) + 1
    return [(x, x + side) for x in (round(i * (w - side) / (many - 1)) for i in range(many))]


def _share(a, b) -> float:
    """How much of box a lies in box b."""
    both = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return both / max(1, (a[2] - a[0]) * (a[3] - a[1]))


def _find_boxes(a: np.ndarray) -> list[tuple[int, float, list[int]]]:
    """[(kind, how sure, [left, top, right, bottom])], surest first."""
    net, found = _network("bubbles"), []
    h, w = a.shape[:2]
    for x0, x1 in _tiles(w, h):
        x = _resized(np.ascontiguousarray(a[:, x0:x1]), 640, 640).transpose(2, 0, 1)[None].astype(np.float32) / 255
        kinds, boxes, sure = net.run(None, {"images": x, "orig_target_sizes": np.array([[x1 - x0, h]], np.int64)})
        for k, b, s in zip(kinds[0], boxes[0], sure[0]):
            if s > .4:
                b = [round(float(v)) for v in b]
                # cut off by the edge of a piece: the next piece has all of it
                cut = b[0] < 3 and x0 or b[2] > x1 - x0 - 3 and x1 < w
                found.append((int(k), float(s) * (.5 if cut else 1), [max(0, b[0]) + x0, max(0, b[1]), b[2] + x0, b[3]]))
    kept = []
    for k, s, b in sorted(found, key=lambda f: -f[1]):
        if not any((k == BUBBLE) == (other == BUBBLE) and max(_share(b, c), _share(c, b)) > .6 for other, _, c in kept):
            kept.append((k, s, b))
    return kept


def _islands(on: np.ndarray) -> list[tuple[slice, slice, np.ndarray]]:
    """The connected areas of a yes-or-no picture: (rows, columns, which spots in that window belong to it)."""
    edge = np.diff(np.pad(on, ((0, 0), (1, 1))).astype(np.int8))
    (row, start), stop = np.nonzero(edge == 1), np.nonzero(edge == -1)[1]
    first = np.searchsorted(row, np.arange(on.shape[0] + 1))  # each row's runs
    top = list(range(len(row)))  # run -> another run of the same island, further up

    def head(i):
        while top[i] != i:
            top[i] = i = top[top[i]]
        return i
    for y in range(1, on.shape[0]):
        i, j = first[y - 1], first[y]
        while i < first[y] and j < first[y + 1]:
            if start[i] < stop[j] and start[j] < stop[i]:
                top[head(j)] = head(i)
            if stop[i] < stop[j]:
                i += 1
            else:
                j += 1
    runs = {}
    for i in range(len(row)):
        runs.setdefault(head(i), []).append(i)
    out = []
    for some in runs.values():
        y0, y1, x0, x1 = row[some].min(), row[some].max() + 1, start[some].min(), stop[some].max()
        its = np.zeros((y1 - y0, x1 - x0), bool)
        for i in some:
            its[row[i] - y0, start[i] - x0:stop[i] - x0] = True
        out.append((slice(y0, y1), slice(x0, x1), its))
    return out


def _find_lines(a: np.ndarray) -> list[list[int]]:
    """Where lines of text are: the network gives a map of how likely each spot is text, its islands are the lines."""
    h, w = a.shape[:2]
    scale = min(1400 / min(h, w), 2)
    H, W = (max(32, round(n * scale / 32) * 32) for n in (h, w))
    x = (_resized(a, W, H)[:, :, ::-1] / 255 - [.485, .456, .406]) / [.229, .224, .225]
    net = _network("lines")
    likely = net.run(None, {net.get_inputs()[0].name: x.transpose(2, 0, 1)[None].astype(np.float32)})[0][0, 0]
    out = []
    for rows, cols, its in _islands(likely > .35):
        if its.sum() < 16 or likely[rows, cols][its].mean() < .45:
            continue
        # the map marks only the core of a line; this much goes around it
        more = 1.7 * its.sum() / (2 * (rows.stop - rows.start + cols.stop - cols.start))
        out.append([max(0, round((cols.start - more) * w / W)), max(0, round((rows.start - more) * h / H)),
                    min(w, round((cols.stop + more) * w / W)), min(h, round((rows.stop + more) * h / H))])
    return out


def _spaced(line: np.ndarray, gap: float = GAP) -> np.ndarray:
    """The line with wider spaces: letterers set words so close that the network reads two as one."""
    h, w = line.shape[:2]
    grey = line.astype(np.int16).max(axis=2)
    paper = np.median(grey)
    ink = (abs(grey - paper) > 60)[h // 6:-(h // 6) or None].any(axis=0)
    edge = np.diff(np.concatenate([[0], ~ink, [0]]).astype(np.int8))
    starts, ends = np.flatnonzero(edge == 1), np.flatnonzero(edge == -1)
    out, last = [], 0
    for s, e in zip(starts, ends):
        if s > 0 and e < w and e - s >= gap * h:
            middle = (s + e) // 2
            out += [line[:, last:middle], np.repeat(line[:, middle:middle + 1], round(WIDER * h), axis=1)]
            last = middle
    return np.concatenate([*out, line[:, last:]], axis=1)


def _read_line(a: np.ndarray, box: list[int]) -> tuple[str, float]:
    """(what it says, how sure)"""
    line = a[box[1]:box[3], box[0]:box[2]]
    if line.shape[0] > 1.5 * line.shape[1]:  # Japanese from top to bottom
        line = np.rot90(line)
    line = _spaced(line)
    h, w = line.shape[:2]
    x = _resized(np.ascontiguousarray(line), max(16, round(w * 48 / h)), 48)[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 127.5 - 1
    net, letters = _network("letters"), _letters()
    out = net.run(None, {net.get_inputs()[0].name: x})[0][0]
    best = out.argmax(1)
    keep = (best > 0) & (best != np.concatenate([[-1], best[:-1]]))  # the same letter again without a gap is one letter
    return "".join(letters[i] for i in best[keep]).strip(), float(out.max(1)[keep].mean()) if keep.any() else 0.0


def _gutters(blank: np.ndarray, slant: float, dirt: float) -> tuple[list[int], int] | None:
    """Where blank lines go across from side to side: their middles on the left side, and how far they fall towards
    the right side."""
    h, w = blank.shape
    fall = round(slant * w)
    if abs(fall) >= h or slant and not fall:
        return None
    rows = np.arange(max(0, -fall), min(h, h - fall))
    if fall:  # each column moved up by as much as the line has fallen there
        down = np.round(fall * np.arange(w) / max(1, w - 1)).astype(int)
        share = blank[rows[:, None] + down, np.arange(w)].mean(axis=1)
    else:
        share = blank.mean(axis=1)
    edge = np.diff(np.concatenate([[0], share > 1 - dirt, [0]]).astype(np.int8))
    found = [int(rows[0]) + (s + e) // 2 for s, e in zip(np.flatnonzero(edge == 1), np.flatnonzero(edge == -1)) if s > 0 and e < len(share)]
    return (found, fall) if found else None


def _panels(a: np.ndarray, right: bool) -> list[np.ndarray]:
    """The panels in reading order, each as a yes-or-no picture of the page made small: the page is cut along its blank
    gutters, first into rows, then each row into columns, and so on.
    shortcut: art that runs over the edge leaves panels together; then the order goes by the bubbles alone. A network
    that finds panels would help, but costs another 120 MB."""
    near, dirt = CLEAN if is_manga(a) else DIRTY
    scale = SMALL / max(a.shape[:2])
    small = _resized(a, max(1, round(a.shape[1] * scale)), max(1, round(a.shape[0] * scale))).astype(np.int16)
    grey = small.mean(axis=2)
    rim = np.concatenate([grey[:2].ravel(), grey[-2:].ravel(), grey[:, :2].ravel(), grey[:, -2:].ravel()])
    if np.median(rim) < 60:  # white on black
        blank = grey < 45
    else:
        light = small[grey > 160]
        level = np.bincount(grey[grey > 160].astype(np.uint8), minlength=256).argmax() if len(light) else 255
        paper = np.median(small[abs(grey - level) < 6], axis=0) if len(light) else 255  # old paper is yellow
        blank = (abs(small - paper).max(axis=2) < near) | (small.min(axis=2) > 235)
    h, w = grey.shape
    rim, out = round(RIM * w), []  # the edge of a scan shows the table or the next page
    blank[:rim] = blank[h - rim:] = blank[:, :rim] = blank[:, w - rim:] = True

    ys, xs = np.mgrid[:h, :w]

    def cut(mine, deep):
        art = mine & ~blank
        rows, cols = np.flatnonzero(art.sum(axis=1) > dirt * mine.any(axis=0).sum()), np.flatnonzero(art.sum(axis=0) > dirt * mine.any(axis=1).sum())
        if len(rows) < .03 * h or len(cols) < .03 * w:
            if deep and out:  # nothing drawn here, but a bubble may reach into it
                out[-1] |= mine
            return
        y0, y1, x0, x1 = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
        empty = (blank | ~mine)[y0:y1, x0:x1]
        for slant, across in CUTS if deep < 6 else ():
            found = _gutters(empty if across else empty.T, slant, dirt)
            if not found:
                continue
            gaps, fall = found
            # how far down (or right) each spot is, seen from where the gutters begin
            place = ys - y0 - fall * (xs - x0) / (x1 - x0) if across else xs - x0 - fall * (ys - y0) / (y1 - y0)
            ends = [-np.inf, *gaps, np.inf]
            parts = [mine & (place >= s) & (place < e) for s, e in zip(ends, ends[1:])]
            for part in parts[::-1] if right and not across else parts:
                cut(part, deep + 1)
            return
        out.append(mine)
    cut(np.ones((h, w), bool), 0)
    return out or [np.ones((h, w), bool)]


def _in_order(boxes: list, right: bool) -> list:
    """Boxes of one panel: apart in height, the upper first; else apart in width; else by the nearest corner."""
    if len(boxes) < 2:
        return boxes
    for low, high in ((1, 3), (0, 2)):
        groups, end = [], None
        for b in sorted(boxes, key=lambda b: b[low]):
            if end is None or b[low] >= end:
                groups.append([])
            groups[-1].append(b)
            end = max(b[high], end or 0)
        if len(groups) > 1:
            return [b for g in (groups[::-1] if right and low == 0 else groups) for b in _in_order(g, right)]
    return sorted(boxes, key=lambda b: b[1] + (-b[2] if right else b[0]))


def in_order(a: np.ndarray, boxes: list, right: bool) -> list:
    """The right order for 98 % of all pairs of bubbles in the OpenMantra manga."""
    panels, groups, scale = _panels(a, right), {}, SMALL / max(a.shape[:2])
    for b in boxes:
        x0, y0, x1, y1 = (int(v * scale) for v in b)
        groups.setdefault(max(range(len(panels)), key=lambda n: panels[n][y0:y1 + 1, x0:x1 + 1].sum(), default=0), []).append(b)
    return [b for n in sorted(groups) for b in _in_order(groups[n], right)]


def is_manga(a: np.ndarray) -> bool:
    """Black and white: most likely manga, which goes from right to left. Yellowed paper has the same tint all over."""
    small = _resized(a, 64, 64).reshape(-1, 3).astype(np.int16)
    tint = small[:, 0] - small[:, 2]
    return bool(np.abs(tint - np.median(tint)).mean() < 5 and np.abs(np.median(tint)) < 40)


# --- the words -------------------------------------------------------------------------------------------------------

_KEEP = {"TV", "FBI", "CIA", "USA", "UFO", "DNA", "NASA", "UK", "EU", "LKW", "PKW", "SOS", "VIP", "DJ", "PC", "ID"}
_ASIAN = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
_LOST = re.compile(r"(?i)\b(?:(?:do|ca|did|does|is|was|could|would|should|have|are)nt|(?:I|you|they)ve|(?:you|they)re|(?:that|what)s)\b")  # an apostrophe
_TITLES = {"MR": "Mr", "MRS": "Mrs", "MS": "Ms", "DR": "Dr", "ST": "St"}


def _joined(lines: list[str]) -> str:
    """The lines of a bubble as one text. Comics are lettered in capitals, which voices spell out or shout."""
    text = ""
    for line in lines:
        glue = "" if not text or (_ASIAN.search(text[-1]) and _ASIAN.search(line[:1])) else " "
        text = text[:-1] + line if re.search(r"\w-$", text) and line[:1].isalpha() else text + glue + line
    text = re.sub(r"\.{2,}|…|・{2,}", "…", text)
    text = re.sub(r"(?<=[^\W\d_]{2})([.,!?;:…]+)(?=[^\W\d_])", r"\1 ", text)  # the network leaves out narrow spaces
    text = re.sub(r"(?<=[!?])(?=\w)", " ", text)
    letters = [c for c in text if c.isalpha() and c.upper() != c.lower()]
    if letters and sum(c.isupper() for c in letters) > .7 * len(letters):
        text = re.sub(r"[^\W\d_]+(?:['’][^\W\d_]+)*", lambda m: m[0] if m[0] in _KEEP else _TITLES.get(m[0]) or m[0].lower(), text)
        text = re.sub(r"(^|[.!?…]\W+)([^\W\d_])", lambda m: m[1] + m[2].upper(), text)
        text = re.sub(r"\bi\b(?!\.\w)", "I", text)
    text = _LOST.sub(lambda m: re.sub("(?i)(?<=n)t$|(?<!n)(?:ve|re|s)$", lambda e: "'" + e[0], m[0]), text)
    return text.strip()


def _words(lines: list[tuple[list[int], str]], text: str) -> list[list]:
    """[x, y, w, h, word, line] for marking what is read; a line's width shared out by letters."""
    out = []
    for n, (b, line) in enumerate(lines, 1):
        at, upright = 0, b[3] - b[1] > 1.5 * (b[2] - b[0])
        for word in line.split() or [line]:
            if upright:
                out.append([b[0], b[1], b[2] - b[0], b[3] - b[1], word, n])
                continue
            at = line.index(word, at)
            each = (b[2] - b[0]) / max(1, len(line))
            out.append([round(b[0] + at * each), b[1], round(len(word) * each), b[3] - b[1], word, n])
            at += len(word)
    return out


# --- how it sounds ---------------------------------------------------------------------------------------------------

def mood(sentence: str, size: float = 1, caption: bool = False, loud: bool = False) -> dict:
    """How to say it: changes to speed, pitch (half tones), volume and the pause after it. It goes by the size of the
    letters next to the others on the page, the mark at the end, and whether the narrator speaks. loud: nearly
    everything here ends with "!", as in old American comics, so that says nothing."""
    end = re.search(r"[!?！？…]*(?=\W*$)", sentence)[0].replace("！", "!").replace("？", "?")
    if caption:
        return {"speed": .95, "pitch": -1.0, "pause": 1.3}
    if size < .72:  # a whisper
        return {"speed": .92, "pitch": .3, "volume": .5}
    if size > 1.45 or "!!" in end:
        return {"speed": 1.08, "pitch": 1.5, "volume": 1.5}
    if "!" in end and "?" in end:
        return {"speed": 1.06, "pitch": 1.8, "volume": 1.2}
    if "…" in end:
        return {"speed": .9, "pitch": -.5, "volume": .85, "pause": 1.5}
    if "!" in end and not loud:
        return {"speed": 1.05, "pitch": .8, "volume": 1.2}
    return {}


def script(bubbles: list[dict], lang: str, skip=(), effects: bool = True) -> list[tuple[str, float, dict]]:
    """(sentence, pause after it, {"at": which bubble, "mood", "sound"}) for the voice."""
    from . import textprep
    out, loud = [], sum(b["text"].rstrip("\"'”’ ").endswith("!") for b in bubbles) > .6 * len(bubbles)
    for n, b in enumerate(bubbles):
        for text, pause in textprep.script(b["text"], lang, skip):
            feel = {"at": n}
            if effects and b.get("sound"):
                feel["sound"], pause = b["sound"], .2
            elif effects:
                feel["mood"] = mood(text, b.get("size", 1), b.get("kind") == "caption", loud)
                pause *= feel["mood"].pop("pause", 1)
            out.append((text, min(pause, .6), feel))
            if feel.get("sound"):
                break
    return out


def _strips(a: np.ndarray) -> list[tuple[int, int]]:
    """A webtoon is one long strip: cut where a line across has the least in it."""
    h, w = a.shape[:2]
    if h < 2.2 * w:
        return [(0, h)]
    busy = a.astype(np.int16).max(axis=2)[:, ::4].std(axis=1)
    cuts, y = [0], 0
    while h - y > 2 * w:
        near = busy[y + w:y + 2 * w]
        quiet = np.flatnonzero(near <= near.min() + 1)
        y += w + int(quiet[len(quiet) // 2])
        cuts.append(y)
    return list(zip(cuts, [*cuts[1:], h]))


def page(a: np.ndarray, right: bool | None = None) -> list[dict]:
    if right is None:
        right = is_manga(a)
    out = []
    for top, end in _strips(a):
        for b in _page(a[top:end], right):
            out.append({**b, "y": b["y"] + top, "words": [[x, y + top, *rest] for x, y, *rest in b["words"]]})
    return out


def _parted(a: np.ndarray, line: list[int], texts: list[list[int]]) -> list[list[int]]:
    """Bubbles that touch: a line that runs on from one into the next is two lines. texts: the surest first."""
    x, y, x2, y2 = line
    beside = sorted((t for t in texts if min(y2, t[3]) - max(y, t[1]) > .5 * (y2 - y) and min(x2, t[2]) - max(x, t[0]) > y2 - y),
                    key=lambda t: t[0] + t[2])
    for one, other in zip(beside, beside[1:]):
        if _share(one, other) > .5 or _share(other, one) > .5:
            continue  # one inside the other
        at = (one[2] + other[0]) // 2 if one[2] < other[0] else other[0] if texts.index(other) < texts.index(one) else one[2]
        if not x < at < x2:
            continue
        # the boxes aren't exact to the letter: take the widest gap near there
        reach = round(1.6 * (y2 - y))
        start = max(x, at - reach)
        gray = a[y:y2, start:min(x2, at + reach)].mean(2)
        blank = gray.min(0) > np.median(gray) - 60
        edges = np.flatnonzero(np.diff(np.concatenate([[0], blank, [0]])))
        if len(edges):
            left, end = max(zip(edges[::2], edges[1::2]), key=lambda run: run[1] - run[0])
            at = int(start + (left + end) // 2)
        if min(at - x, x2 - at) > .5 * (y2 - y):
            return [[x, y, at, y2], *_parted(a, [at, y, x2, y2], texts)]
    return [line]


def _page(a: np.ndarray, right: bool) -> list[dict]:
    """The bubbles of a page in reading order: {x, y, w, h, text, kind, sound, size, words}. kind: "speech", "caption" (the
    narrator) or "sound" (lettering in the picture that says BOOM). size: of its letters, next to the
    usual on this page. right: read from right to left."""
    from . import sounds
    boxes = _find_boxes(a)
    texts = [b for k, s, b in boxes if k == IN_BUBBLE and s > .5]
    lines = [part for line in _find_lines(a) for part in _parted(a, line, texts)]
    loose = [b for k, s, b in boxes if k == LOOSE]
    bubbles = [b for k, _, b in boxes if k == BUBBLE]
    found = {}  # text box -> its lines
    for line in lines:
        home = next((tuple(b) for b in (*texts, *loose) if _share(line, b) > .5), None) or tuple(line)
        found.setdefault(home, []).append(line)
    with ThreadPoolExecutor(2) as pool:
        said = dict(zip(map(tuple, lines), pool.map(lambda b: _read_line(a, b), lines)))
    out, sizes = {}, []
    for home, its in found.items():
        inside = list(home) in texts
        its = [l for l in its if said[tuple(l)][1] > (.5 if inside else .8) and re.search(r"\w|[.!?…]", said[tuple(l)][0])]
        upright = sum(l[3] - l[1] > 1.5 * (l[2] - l[0]) for l in its) > len(its) / 2
        if upright:
            thick = median(l[2] - l[0] for l in its)
            its = [l for l in its if l[2] - l[0] > .55 * thick]  # not the small readings beside Japanese signs
        its.sort(key=lambda l: -l[2] if upright else l[1] + l[3])
        rows = []
        for l in its:  # two pieces of one line
            if rows and not upright and l[1] + l[3] < 2 * rows[-1][-1][3] - .5 * (l[3] - l[1]):
                rows[-1].append(l)
            else:
                rows.append([l])
        its = [l for row in rows for l in sorted(row)]
        read = [(l, said[tuple(l)][0]) for l in its]
        text = _joined([t for _, t in read])
        if not re.search(r"\w", text):
            continue
        size = median(l[2] - l[0] if upright else l[3] - l[1] for l in its)
        sound = sounds.name(text)
        if not inside and not sound and not _worth_reading(text):
            continue  # a sign on a wall, a page number
        box = [min(l[0] for l in its), min(l[1] for l in its), max(l[2] for l in its), max(l[3] for l in its)]
        around = next((b for b in bubbles if _share(box, b) > .7), None)
        caption = inside and (not around or _square(a, around))
        if inside and not sound:
            sizes.append(size)
        out[tuple(box)] = {"text": text, "kind": "sound" if sound else "caption" if caption else "speech", "size": size,
                           "sound": sound, "words": _words(read, text)}
    usual, done = median(sizes) if sizes else 0, []
    for box in in_order(a, list(out), right):
        b = out[box]
        done.append({"x": box[0], "y": box[1], "w": box[2] - box[0], "h": box[3] - box[1], "text": b["text"], "kind": b["kind"],
                     "sound": b["sound"], "words": b["words"], "size": round(b["size"] / usual, 2) if usual else 1})
    return done


def _square(a: np.ndarray, box: list[int]) -> bool:
    """A box with corners is the narrator's; a speech bubble is round. Looks at the paper around the letters: how much
    of the space from its first to its last spot in each row it takes."""
    more = max(4, (box[3] - box[1]) // 8)
    part = a[max(0, box[1] - more):box[3] + more, max(0, box[0] - more):box[2] + more].astype(np.int16)
    h, w = part.shape[:2]
    if min(h, w) < 20:
        return False
    inner = part[h // 4:-(h // 4), w // 4:-(w // 4)]
    paper = np.median(inner[inner.max(axis=2) > np.median(inner.max(axis=2)) - 20], axis=0)
    rows, cols, its = max(_islands(abs(part - paper).max(axis=2) < 45), key=lambda i: i[2].sum(), default=(None,) * 3)
    if rows is None or its.shape[0] < .5 * h or its.shape[1] < .5 * w:
        return False
    if rows.start == 0 and rows.stop == h or cols.start == 0 and cols.stop == w:
        return False  # no line around it
    first, last = its.argmax(axis=1), its.shape[1] - its[:, ::-1].argmax(axis=1)
    return bool((last - first)[its.any(axis=1)].sum() > .93 * its.size)


def _worth_reading(text: str) -> bool:
    """Text in the open, outside of bubbles: a cry or a whole sentence, not the name of a shop."""
    return bool(re.search(r"[!?！？…]\W*$", text)) and len(text) > 1 or len(text.split()) > 4 or len(_ASIAN.findall(text)) > 7


# --- comic files -----------------------------------------------------------------------------------------------------

def is_comic(path: str) -> bool:
    return Path(path).suffix.lower() in ARCHIVES + PICTURES


def _natural(name: str) -> list:
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"(\d+)", name.lower()) if p]


class Book:
    """The pages of a comic: a CBZ or CBR file, a PDF, a folder of pictures, or one picture."""
    def __init__(self, path: str):
        from .documents import _cache_file
        if not Path(path).exists():
            raise SystemExit(f"r4u: there is no {path}")
        self.path, self.title = Path(path), Path(path).stem
        self.lock, self.tmp, self.manga = threading.Lock(), None, None  # manga: what the file itself says
        kind = self.path.suffix.lower()
        if self.path.is_dir():
            self._folder(self.path)
        elif kind == ".pdf":
            import pymupdf
            try:
                self.doc = pymupdf.open(path)
                self.pages = list(range(len(self.doc)))
            except Exception:  # damaged, or it wants a password
                raise SystemExit(f"r4u: {self.path.name} is damaged or needs a password") from None
        elif kind in PICTURES:
            self.pages = [self.path]
        elif zipfile.is_zipfile(path):  # also many a file that is called .cbr
            self.zip = zipfile.ZipFile(path)
            self._names(self.zip.namelist(), lambda name: self._part(name))
        else:
            self._unpack()
        if not self.pages:
            raise SystemExit(f"r4u: there are no pictures in {self.path.name}")
        same = str(self.path.resolve()).encode()
        if self.path.is_file():  # by what is in it: the window gets each file anew
            with open(path, "rb") as f:
                same = f.read(1 << 20) + str(self.path.stat().st_size).encode()
        self.cache = _cache_file(str(path)).with_name(f"comic-{hashlib.sha256(same).hexdigest()[:32]}.json")
        self.known = {}

    def _part(self, name: str) -> bytes:
        from .documents import _part
        return _part(self.zip, name)

    def _folder(self, folder: Path):
        files = {str(f.relative_to(folder)): f for f in folder.rglob("*") if f.is_file() and not f.is_symlink()}
        self._names(files, lambda name: files[name].read_bytes())
        self.pages = [files[p] for p in self.pages]

    def _names(self, names, read):
        self.pages = sorted((n for n in names if Path(n).suffix.lower() in PICTURES and "__MACOSX" not in n and not Path(n).name.startswith(".")),
                            key=_natural)
        if info := next((n for n in names if Path(n).name.lower() == "comicinfo.xml"), None):
            said = re.search(r"<Manga>\s*(\w+)", read(info).decode("utf-8", "replace"))
            if said and said[1] in ("No", "YesAndRightToLeft"):
                self.manga = said[1] != "No"

    def _unpack(self):
        """RAR and 7z, with libarchive's tar. Windows has that one built in."""
        tar = shutil.which("bsdtar") or (shutil.which("tar") if sys.platform == "win32" else None)
        if not tar:
            raise SystemExit(f"r4u: opening {self.path.suffix} files needs bsdtar (libarchive). A CBZ file works without it")
        self.tmp = tempfile.TemporaryDirectory(prefix="r4u-comic-", ignore_cleanup_errors=True)
        if subprocess.run([tar, "-xf", str(self.path.resolve()), "-C", self.tmp.name], capture_output=True).returncode:
            raise SystemExit(f"r4u: {self.path.name} is damaged or not what its name says")
        self._folder(Path(self.tmp.name))

    def picture(self, n: int) -> np.ndarray:
        page = self.pages[n]
        try:
            with self.lock:  # neither zip files nor PDFs can be read from two threads
                if isinstance(page, int):
                    import pymupdf
                    size = self.doc[page].rect
                    zoom = 1800 / max(1, min(max(size.width, size.height), 2 * min(size.width, size.height)))
                    data = self.doc[page].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
                else:
                    data = str(page) if isinstance(page, Path) else self._part(page)
            return picture(data)
        except (Exception, SystemExit):  # one damaged page is no reason to stop
            return np.full((64, 64, 3), 255, np.uint8)

    def right(self) -> bool:
        """Does it go from right to left? What you set, else what the file says, else what most of its pages look like."""
        from . import config
        order = config.load()["comic_order"]
        if order in ("left", "right"):
            return order == "right"
        if self.manga is not None:
            return self.manga
        n = len(self.pages)
        some = sorted({min(n - 1, round(n * f)) for f in (.2, .35, .5, .65, .8)})
        return sum(is_manga(self.picture(i)) for i in some) * 2 > len(some)

    def chapters(self):
        """Yields the pages in lists, as chapters with "bubbles" for the daemon: first at once what was read before, then
        what is new, a few pages at a time, so that the voice can begin after the first."""
        right = self.right()
        try:
            kept = json.loads(self.cache.read_text(encoding="utf-8"))
            if kept["version"] == VERSION and kept["right"] == right:
                self.known = {int(n): p for n, p in kept["pages"].items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        first = next((n for n in range(len(self.pages)) if n not in self.known), len(self.pages))
        if first:
            yield [self._chapter(n) for n in range(first)]
        with ThreadPoolExecutor(2) as pool:
            for at in range(first, len(self.pages), 2):
                some = [n for n in range(at, min(at + 2, len(self.pages))) if n not in self.known]
                self.known.update(zip(some, pool.map(lambda n: page(self.picture(n), right), some)))
                self._keep(right)
                yield [self._chapter(n) for n in range(at, min(at + 2, len(self.pages)))]

    def _keep(self, right: bool):
        try:
            self.cache.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.cache.write_text(json.dumps({"version": VERSION, "right": right, "pages": self.known}), encoding="utf-8")
        except OSError:  # a full disk: it reads all the same
            pass

    def _chapter(self, n: int) -> dict:
        bubbles = [{k: b[k] for k in ("text", "kind", "sound", "size")} for b in self.known[n]]
        return {"title": "", "text": "\n\n".join(b["text"] for b in bubbles), "bubbles": bubbles, "page": n}


def text(path: str) -> tuple[str, list[dict]]:
    """(title, a chapter of plain text per page), to save a comic as audio or for other apps."""
    book = Book(path)
    return book.title, [{"title": "", "text": c["text"]} for some in book.chapters() for c in some if c["text"]]


def read(book: Book, key: str, start_over=False, queue=False, wait=False) -> dict:
    """Send a comic to the voice page by page. Returns what the first page with text got as an answer; the rest follows
    in the background, or before it returns with `wait`."""
    from .cli import request
    pages, first = book.chapters(), []
    for some in pages:
        first += some
        if any(c["bubbles"] for c in first):
            break
    reply = request("say", chapters=first, title=book.title, key=key, start_over=start_over, queue=queue, growing=True)

    def rest():
        try:
            for some in pages:
                if request("more", key=key, chapters=some).get("gone"):
                    return  # stopped, or something else is being read
        finally:
            request("more", key=key, chapters=[], done=True)
    if reply.get("ok") and reply.get("sentences"):
        rest() if wait else threading.Thread(target=rest, daemon=True).start()
    return reply
