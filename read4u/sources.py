"""Where text comes from: the highlighted text, the clipboard, or a file."""
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path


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


def read_file(path: str, pages: str | None = None) -> str:
    p = Path(path)
    if p.suffix.lower() != ".pdf":
        return p.read_text(errors="replace")
    import pymupdf
    with pymupdf.open(p) as doc:
        a, _, b = (pages or f"1-{doc.page_count}").partition("-")
        return "\n\n".join(_pdf_pages(doc)[int(a) - 1:int(b or a)])


def _pdf_pages(doc) -> list[str]:
    """The text of each page without running heads and page numbers. Text blocks are about paragraphs;
    a blank line between them keeps the paragraph pause."""
    return _strip_running_heads(["\n\n".join(b[4].strip() for b in page.get_text("blocks") if b[6] == 0) for page in doc])


def _strip_running_heads(pages: list[str]) -> list[str]:
    """Drop page numbers and header/footer lines that repeat on many pages."""
    def key(line):
        return re.sub(r"\d+", "#", line.strip())
    edges = Counter(key(l) for p in pages for l in (p.strip().splitlines()[:2] + p.strip().splitlines()[-2:]))
    repeated = {k for k, n in edges.items() if n >= max(3, len(pages) // 3)}
    out = []
    for p in pages:
        lines = p.strip().splitlines()
        head, body, tail = lines[:2], lines[2:-2], lines[-2:] if len(lines) > 4 else []
        if len(lines) <= 4:
            head, body = lines, []
        keep = [l for l in head if key(l) not in repeated and not re.fullmatch(r"\s*\d+\s*", l)]
        keep += body + [l for l in tail if key(l) not in repeated and not re.fullmatch(r"\s*\d+\s*", l)]
        out.append("\n".join(keep))
    return out


def pdf_chapters(path: str, pages_per_part: int = 10) -> tuple[str, list[dict]]:
    """(title, [{"title", "text"}]): chapters from the PDF's outline, else parts of N pages."""
    import pymupdf
    with pymupdf.open(path) as doc:
        pages = _pdf_pages(doc)
        title = (doc.metadata or {}).get("title") or Path(path).stem
        toc = [(t, max(1, pg)) for lvl, t, pg in doc.get_toc() if lvl == 1 and pg > 0]
    if toc:
        starts = [pg for _, pg in toc] + [len(pages) + 1]
        chapters = [{"title": t.strip(), "text": "\n\n".join(pages[starts[i] - 1:starts[i + 1] - 1])}
                    for i, (t, _) in enumerate(toc)]
        if starts[0] > 1:  # front matter before the first outline entry
            chapters.insert(0, {"title": "Start", "text": "\n\n".join(pages[:starts[0] - 1])})
    else:
        chapters = [{"title": f"Pages {i + 1}-{min(i + pages_per_part, len(pages))}",
                     "text": "\n\n".join(pages[i:i + pages_per_part])}
                    for i in range(0, len(pages), pages_per_part)]
    return title, [c for c in chapters if c["text"].strip()]
