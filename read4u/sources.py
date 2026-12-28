"""Where text comes from: the highlighted text, the clipboard, or a file."""
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

from . import booktext, documents


def _run(cmd: list[str]) -> str:
    if not shutil.which(cmd[0]):
        raise SystemExit(f"r4u: needs {cmd[0]} (install it, e.g. wl-clipboard or xclip)")
    return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout


def selection(primary: bool = True) -> str:
    """primary=True: the highlighted text; False: the clipboard."""
    if sys.platform == "win32":
        from . import win
        return win.selection() if primary else (win.get_clipboard() or "")
    if os.environ.get("WAYLAND_DISPLAY"):
        return _run(["wl-paste", "--no-newline"] + (["--primary"] if primary else []))
    return _run(["xclip", "-o", "-selection", "primary" if primary else "clipboard"])


def book(path: str, pages: str | None = None) -> tuple[str, list[dict]]:
    """(title, [{"title", "text"}]) of a file or a web address."""
    if documents.URL.fullmatch(path):
        return documents.web(path)
    kind = Path(path).suffix.lower()
    if kind == ".pdf":
        return pdf_chapters(path, pages=pages)
    if kind == ".epub":
        return documents.epub(path)
    if kind == ".docx":
        return documents.docx(path)
    from . import comic
    if comic.is_comic(path):
        return comic.text(path)
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    if "\0" in text[:4000]:
        raise SystemExit(f"r4u: can't read {kind or 'this kind of'} files. PDF, EPUB, Word (.docx), HTML, text and comics (.cbz) work")
    title = Path(path).stem
    if kind in (".html", ".htm", ".xhtml"):
        heading, text = documents.html_text(text)
        title = heading or title
    return title, [{"title": "", "text": text}]


def read_file(path: str, pages: str | None = None) -> str:
    return "\n\n".join(c["text"] for c in book(path, pages)[1])


_NOTE = re.compile(r"[\s\d,;*†‡§\[\]()–-]*[\d*†‡§][\s\d,;*†‡§\[\]()–-]*")  # what a footnote mark is made of


def _without_notes(page) -> str:
    """A page's text, a blank line between its blocks, without footnote marks (or "queer¹²" is read "queer twelve")
    and without the notes in small print at the bottom, which would cut a sentence in two that goes on overleaf.
    shortcut: a small raised number is always taken for a mark, so the exponent of 10² goes too; needs a look at formulas."""
    import pymupdf
    blocks, sizes = [], Counter()
    for b in page.get_text("dict", flags=pymupdf.TEXTFLAGS_BLOCKS)["blocks"]:
        lines, before, marked = [], None, False
        for line in b.get("lines", []):
            text = ""
            for s in line["spans"]:
                raised = before and s["size"] < .9 * before["size"] and 0 < before["origin"][1] - s["origin"][1] < before["size"]
                if _NOTE.fullmatch(s["text"]) and (raised or s["flags"] & pymupdf.TEXT_FONT_SUPERSCRIPT):
                    marked = marked or not before  # the block starts with one: a note
                    continue
                text += s["text"]
                if s["text"].strip():
                    before = s
                    sizes[round(s["size"], 1)] += len(s["text"])
            lines.append(text)
        text = "\n".join(l for l in lines if l.strip()).strip()
        if text:
            blocks.append((text, before["size"], marked or re.match(r"\d{1,3}\.?\s|[*†‡§]", text)))
    body = sizes.most_common(1)[0][0] if sizes else 0
    small = len(blocks)
    while small and blocks[small - 1][1] < .92 * body:
        small -= 1
    note = next((i for i in range(small, len(blocks)) if blocks[i][2]), len(blocks))
    rest = [b[0] for b in blocks[note:] if re.fullmatch(r"\s*\d+\s*", b[0])]  # the page number, for booktext.strip_running_heads
    return "\n\n".join([b[0] for b in blocks[:note]] + rest)


def _joined(pages: list[str]) -> str:
    """Pages in one text. A sentence that goes on overleaf is not cut in two."""
    return re.sub(r"(?<=[^\W\d]|[,;-])\n\n(?=[^\W\d_A-ZÀ-Þ])", "\n", "\n\n".join(p for p in pages if p.strip()))


def _pdf_pages(doc, path: str, first: int, last: int) -> list[str]:
    """The text of each page without running heads and page numbers. Text blocks are about paragraphs;
    a blank line between them keeps the paragraph pause. Scanned pages first to last go through OCR."""
    pages = [_without_notes(page) for page in doc]
    scans = [i for i in range(first, last) if not pages[i].strip() and doc[i].get_images()]
    if scans:
        found = documents.scanned(doc, path, scans)
        pages = [p or found.get(i, "").strip() for i, p in enumerate(pages)]
    return booktext.strip_running_heads(booktext.strip_sources(pages), [t for _, t, _ in doc.get_toc()])


def pdf_cover(path: str) -> tuple[str, bytes]:
    """(author, the cover as JPEG) of a PDF; empty when it has none. The first page counts as a cover when
    a fifth of it is not blank paper: a page of text prints on far less, a picture or a colour on more."""
    import pymupdf
    with pymupdf.open(path) as doc:
        author = ((doc.metadata or {}).get("author") or "").strip()
        page = doc[0]
        small = page.get_pixmap(matrix=pymupdf.Matrix(*[100 / max(page.rect.width, 1)] * 2), colorspace=pymupdf.csGRAY).samples
        if sum(v < 235 for v in small) < len(small) / 5:
            return author, b""
        zoom = 1000 / max(page.rect.width, 1)
        return author, page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("jpeg", jpg_quality=88)


LONG = 60000  # characters, over an hour of reading


def _openings(outline: list, text: list[str]) -> list[tuple[str, int]]:
    """(title, page) of each chapter: the top level of the outline. Where one of those is LONG, such as the book's own
    title or a "Part One" above all chapters, also what is listed below it."""
    toc = [(lvl, t, max(1, pg)) for lvl, t, pg, *_ in outline if pg > 0]
    kept = [i for i, (lvl, *_) in enumerate(toc) if lvl == 1]
    for level in range(2, max((lvl for lvl, *_ in toc), default=0) + 1):
        finer = []
        for i, after in zip(kept, kept[1:] + [len(toc)]):
            end = toc[after][2] if after < len(toc) else len(text) + 1
            finer.append(i)
            if sum(map(len, text[toc[i][2] - 1:end - 1])) > LONG:
                finer += [n for n in range(i + 1, after) if toc[n][0] == level]
        kept = finer
    return [toc[i][1:] for i in kept]


def pdf_chapters(path: str, pages_per_part: int = 10, pages: str | None = None) -> tuple[str, list[dict]]:
    """(title, [{"title", "text"}]): chapters from the PDF's outline, else parts of N pages, without the
    title page, contents and such. `pages`: "3" or "3-10", with everything on them."""
    import pymupdf
    with pymupdf.open(path) as doc:
        first, last = 1, doc.page_count
        if pages:
            m = re.fullmatch(r"(\d+)(?:-(\d+))?", pages)
            if not m or not 1 <= int(m[1]) <= int(m[2] or m[1]) or int(m[1]) > last:
                raise SystemExit(f"r4u: --pages takes a page or a range like 3-10; this PDF has {last} pages")
            first, last = int(m[1]), min(last, int(m[2] or m[1]))
        text = _pdf_pages(doc, path, first - 1, last)
        title = (doc.metadata or {}).get("title") or Path(path).stem
        outline = doc.get_toc()
    if not pages:
        text = booktext.drop_front_pages(text, title, [t for _, t, _ in outline])
    toc = _openings(outline, text)
    if pages:
        chapters = [{"title": "", "text": _joined(text[first - 1:last])}]
    elif toc:
        starts = [pg for _, pg in toc] + [len(text) + 1]
        chapters = [{"title": t.strip(), "text": _joined(text[starts[i] - 1:starts[i + 1] - 1])}
                    for i, (t, _) in enumerate(toc)]
        if starts[0] > 1:  # front matter before the first outline entry
            chapters.insert(0, {"title": "Start", "text": _joined(text[:starts[0] - 1])})
    else:
        chapters = [{"title": f"Pages {i + 1}-{min(i + pages_per_part, len(text))}",
                     "text": _joined(text[i:i + pages_per_part])}
                    for i in range(0, len(text), pages_per_part)]
    chapters = [c for c in chapters if c["text"].strip()]
    return title, chapters if pages else booktext.drop_front_chapters(title, chapters)
