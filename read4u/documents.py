"""Files and web pages -> (title, [{"title", "text"}]): chapters of plain text, paragraphs apart by blank lines."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote
from xml.etree import ElementTree

from . import booktext

MAX_PAGE = 50 << 20    # bytes of a web page or a linked PDF
MAX_PART = 100 << 20   # unpacked size of one part of an EPUB or Word file: no zip bombs
URL = re.compile(r"https?://\S+")


class _Text(HTMLParser):
    """HTML -> text, a blank line around every block. Leaves out what nobody wants read: scripts, footnote marks."""
    SKIP = {"script", "style", "head", "nav", "sup", "svg", "template", "rt", "rp"}
    INLINE = {"a", "abbr", "b", "bdi", "bdo", "big", "cite", "code", "del", "dfn", "em", "font", "i", "img", "ins", "kbd",
              "mark", "q", "ruby", "s", "samp", "small", "span", "strong", "sub", "time", "tt", "u", "var", "wbr"}
    VOID = {"img", "wbr", "br", "hr", "input", "link", "meta", "source", "area", "base", "col", "embed", "track"}

    def __init__(self):
        super().__init__()
        self.out, self.skipping, self.heading, self.in_heading = [], [], "", False

    def handle_starttag(self, tag, attrs):
        if tag in self.VOID:
            self.out.append("" if tag in self.INLINE else "\n")
        elif self.skipping or tag in self.SKIP:
            self.skipping.append(tag)
        elif tag not in self.INLINE:
            self.out.append("\n\n")
            self.in_heading = tag in ("h1", "h2", "h3") and not self.heading.strip()

    def handle_startendtag(self, tag, attrs):  # <title/> or <a id="x"/> in XHTML: opens nothing
        if tag not in self.INLINE:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if self.skipping:
            if tag in self.skipping:  # an unclosed tag inside doesn't swallow the rest
                del self.skipping[len(self.skipping) - 1 - self.skipping[::-1].index(tag):]
        elif tag not in self.INLINE and tag not in self.VOID:
            self.out.append("\n\n")
            self.in_heading = False

    def handle_data(self, data):
        if not self.skipping:
            data = re.sub(r"\s+", " ", data)
            self.out.append(data)
            if self.in_heading:
                self.heading += data


def html_text(html: str) -> tuple[str, str]:
    """(first heading, text)"""
    p = _Text()
    p.feed(html)
    p.close()
    text = re.sub(r" *\n *", "\n", "".join(p.out))
    return p.heading.strip(), re.sub(r"\n{3,}", "\n\n", text).strip()


def _part(z: zipfile.ZipFile, name: str) -> bytes:
    if z.getinfo(name).file_size > MAX_PART:
        raise SystemExit(f"r4u: {name} in this file is too large")
    return z.read(name)


def _open_zip(path: str) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise SystemExit(f"r4u: {Path(path).name} is damaged or not what its name says") from None


def epub(path: str) -> tuple[str, list[dict]]:
    ns = {"o": "http://www.idpf.org/2007/opf", "d": "http://purl.org/dc/elements/1.1/",
          "c": "urn:oasis:names:tc:opendocument:xmlns:container"}
    with _open_zip(path) as z:
        names = set(z.namelist())
        if "META-INF/rights.xml" in names or "META-INF/sinf.xml" in names:
            raise SystemExit("r4u: this book is copy-protected (DRM), so it can't be read aloud")
        try:
            opf = ElementTree.fromstring(_part(z, "META-INF/container.xml")).find(".//c:rootfile", ns).get("full-path")
            root = ElementTree.fromstring(_part(z, opf))
        except (KeyError, AttributeError, ElementTree.ParseError):
            raise SystemExit("r4u: this EPUB is damaged") from None

        def at(href, base=opf):  # links are relative to the file they stand in
            return os.path.normpath(str(PurePosixPath(base).parent / unquote(href.split("#")[0]))).replace("\\", "/")
        items = {i.get("id"): i for i in root.iterfind(".//o:manifest/o:item", ns)}
        labels = {}
        for i in items.values():  # the table of contents: EPUB 3 has a nav page, EPUB 2 an .ncx
            toc = at(i.get("href", ""))
            if toc not in names:
                continue
            if "nav" in (i.get("properties") or "").split():
                for href, label in re.findall(r"<a\b[^>]*\bhref=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", _part(z, toc).decode("utf-8", "replace"), re.S):
                    labels.setdefault(at(href, toc), html_text(label)[1])
            elif i.get("media-type") == "application/x-dtbncx+xml":
                for point in ElementTree.fromstring(_part(z, toc)).iter("{*}navPoint"):
                    label, src = point.find("{*}navLabel/{*}text"), point.find("{*}content")
                    if label is not None and src is not None:
                        labels.setdefault(at(src.get("src", ""), toc), (label.text or "").strip())
        title = root.findtext(".//d:title", "", ns).strip() or Path(path).stem
        files = []   # (name in the table of contents or "", heading, text)
        for ref in root.iterfind(".//o:spine/o:itemref", ns):
            item = items.get(ref.get("idref"))
            if item is None or ref.get("linear") == "no" or "nav" in (item.get("properties") or "").split():
                continue
            name = at(item.get("href", ""))
            if name not in names:
                continue
            heading, text = html_text(_part(z, name).decode("utf-8", "replace"))
            if text:
                files.append((labels.get(name, ""), heading, text))
    texts = booktext.strip_sources([text for _, _, text in files])
    files = [(label, heading, text) for (label, heading, _), text in zip(files, texts) if text]
    real = [f for f in files if not booktext.is_front(f[2], f[0] or f[1], title, labels.values())]
    chapters = []
    for label, heading, text in real or files:
        name = label or (heading if not labels else "")
        if name or not chapters:
            chapters.append({"title": name or "Start", "text": text})
        else:  # a chapter that goes on in the next file
            chapters[-1]["text"] += "\n\n" + text
    return title, chapters


def docx(path: str) -> tuple[str, list[dict]]:
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with _open_zip(path) as z:
        try:
            body = ElementTree.fromstring(_part(z, "word/document.xml")).find(f"{w}body")
        except (KeyError, ElementTree.ParseError):
            raise SystemExit(f"r4u: {Path(path).name} is not a Word document (.docx)") from None
    chapters = [{"title": "Start", "text": ""}]
    for p in body.iter(f"{w}p"):
        line = "".join({f"{w}t": e.text or "", f"{w}tab": " ", f"{w}br": "\n", f"{w}cr": "\n"}.get(e.tag, "") for e in p.iter()).strip()
        style = p.find(f"{w}pPr/{w}pStyle")
        # style ids are localized: Heading1, berschrift1 (German Word drops the umlaut), Titre1...
        if line and style is not None and re.fullmatch(r"(?i)(heading|.?berschrift|titre|t.tulo|titolo)1", style.get(f"{w}val", "")):
            chapters.append({"title": line, "text": ""})
        elif line:
            chapters[-1]["text"] += line + "\n\n"
    title = Path(path).stem
    return title, booktext.drop_front_chapters(title, [c for c in chapters if c["text"].strip()])


def web(url: str) -> tuple[str, list[dict]]:
    """The article on a page, without menus, ads and comments. A link to a PDF or EPUB works too."""
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; Read4U)"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data, kind = r.read(MAX_PAGE + 1), r.headers.get_content_type()
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise SystemExit(f"r4u: can't open {url} ({getattr(e, 'reason', None) or e})") from None
    if len(data) > MAX_PAGE:
        raise SystemExit("r4u: that page is too large")
    suffix = ".pdf" if data[:5] == b"%PDF-" else ".epub" if kind == "application/epub+zip" else ""
    if suffix:
        from .sources import book
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / ((PurePosixPath(unquote(url.split("?")[0])).stem or "page") + suffix)
            f.write_bytes(data)
            return book(str(f))
    if kind == "text/plain":
        return url, [{"title": "", "text": data.decode("utf-8", "replace")}]
    import trafilatura
    page = trafilatura.bare_extraction(data, url=url, include_comments=False, include_tables=False, with_metadata=True)
    if not page or not page.text:
        raise SystemExit("r4u: found no article on that page. Mark the text on it and have that read instead")
    return page.title or url, [{"title": page.title or "", "text": page.text.replace("\n", "\n\n")}]


def ocr_langs() -> str:
    """The installed Tesseract languages to look for: German, English and that of the desktop. German first: with
    eng first, capital umlauts (Ü, Ä) come out bare; English reads the same either way.
    shortcut: scans in another language lose some accents; each further language makes it slower."""
    own = {"es": "spa", "fr": "fra", "it": "ita", "pt": "por", "hi": "hin", "ja": "jpn", "zh": "chi_sim"}.get(
        (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "")[:2])
    have = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout.split()
    return "+".join(l for l in ("deu", "eng", own) if l in have) or "eng"


def _cache_file(path: str) -> Path:
    st = os.stat(path)
    base = Path(os.environ.get("LOCALAPPDATA" if sys.platform == "win32" else "XDG_CACHE_HOME") or Path.home() / ".cache")
    name = hashlib.sha256(f"{Path(path).resolve()}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:32]
    return base / "read4u" / "ocr" / f"{name}.json"


def scanned(doc, path: str, wanted: list[int]) -> dict[int, str]:
    """Text of the given pages, which are pictures: found with Tesseract, and kept, since a book takes minutes."""
    if not shutil.which("tesseract"):
        print("r4u: some pages are scans; install tesseract to have them read", file=sys.stderr)
        return {}
    cache = _cache_file(path)
    try:
        known = {int(k): v for k, v in json.loads(cache.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError):
        known = {}
    todo = [i for i in wanted if i not in known]
    if not todo:
        return known
    langs = ocr_langs()

    def read(png):
        return subprocess.run(["tesseract", "-", "-", "-l", langs], input=png, capture_output=True,
                              env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout.decode("utf-8", "replace").replace("\f", "")
    with ThreadPoolExecutor(4) as pool:
        for at in range(0, len(todo), 8):  # a few at a time: page pictures are large
            print(f"\rr4u: reading scanned pages, {at} of {len(todo)}", end="", file=sys.stderr, flush=True)
            some = todo[at:at + 8]
            known.update(zip(some, pool.map(read, [doc[i].get_pixmap(dpi=200, colorspace="gray").tobytes("png") for i in some])))
    print(f"\rr4u: read {len(todo)} scanned pages          ", file=sys.stderr)
    cache.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    cache.write_text(json.dumps(known), encoding="utf-8")
    return known
