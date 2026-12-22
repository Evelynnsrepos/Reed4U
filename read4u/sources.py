"""Where text comes from: the highlighted text, the clipboard, or a file."""
import os
import shutil
import subprocess
import sys
from pathlib import Path


def _run(cmd: list[str]) -> str:
    if not shutil.which(cmd[0]):
        raise SystemExit(f"r4u: needs {cmd[0]} (install it, e.g. wl-clipboard or xclip)")
    return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout


def selection(primary: bool = True) -> str:
    """primary=True: the highlighted text; False: the clipboard."""
    if sys.platform == "win32":
        raise SystemExit("r4u: selection on Windows comes in milestone 3")
    if os.environ.get("WAYLAND_DISPLAY"):
        return _run(["wl-paste", "--no-newline"] + (["--primary"] if primary else []))
    return _run(["xclip", "-o", "-selection", "primary" if primary else "clipboard"])


def read_file(path: str, pages: str | None = None) -> str:
    p = Path(path)
    if p.suffix.lower() != ".pdf":
        return p.read_text(errors="replace")
    import pymupdf
    with pymupdf.open(p) as doc:
        first, last = 1, doc.page_count
        if pages:
            a, _, b = pages.partition("-")
            first, last = int(a), int(b or a)
        return "\n\n".join(doc[i].get_text() for i in range(first - 1, min(last, doc.page_count)))
