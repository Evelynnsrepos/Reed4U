"""What of a book is worth reading aloud: not its title page, copyright page and table of contents, nor the lines
that come back at the top or bottom of its pages (running heads, page numbers, the site a PDF came from)."""
import re
from collections import Counter, defaultdict

EDGE = 3     # lines at the top and bottom of a page where running heads and page numbers stand
GAP = 4      # pages between two of the same running head: left and right pages differ, chapter openings have none
SHORT = 6000   # characters. A longer "Cover" or "Copyright" has real text in it as well

_PAGE_NUMBER = re.compile(r"[-–—\s|\[]*(?:(?:page|seite|p\.|s\.)\s*)?(?:\d+|(?=[ivxl])l?x{0,3}(?:ix|iv|v?i{0,3}))(?:\s*(?:/|of|von)\s*\d+)?[-–—\s|\]]*", re.I)
_ROMAN = re.compile(r"[IVXL]+")   # in capitals alone on a line: a chapter's number
_ADDRESS = re.compile(r"(?:[^\W\d][\w'’]*:?\s+){0,5}[<(\[]?(?:https?://\S+|(?:www\.)?(?:[a-z0-9-]+\.)+[a-z]{2,12}(?:/\S*)?)[>)\].]?", re.I)
_CHAPTER = re.compile(r"(?:chapter|part|book|kapitel|teil|buch|chapitre|partie|cap[ií]tulo|capitolo|parte)\s+\d+\W*", re.I)

_FRONT = re.compile(
    r"(?:front |book )?cover(?: page| image)?|half[ -]?title(?: page)?|title(?:[ -]?page)?|frontispiece|colophon|imprint|legal notice"
    r"|copyright(?: page| notice| information)?|also by\b.*|(?:other )?books by\b.*|by the same author|newsletter(?: sign[ -]?up)?"
    r"|umschlag|cover(?:bild|seite)|titel(?:seite|blatt|ei)?|impressum|weitere bücher\b.*"
    r"|couverture|page de titre|du même auteur|portada|portadilla|créditos|copertina|frontespizio|capa|folha de rosto", re.I)
_CONTENTS = re.compile(
    r"(?:table of |brief |detailed )?contents(?: page)?|toc|index|list of (?:figures|tables|illustrations|maps)"
    r"|inhalt|inhaltsverzeichnis|inhaltsübersicht|(?:stichwort|abbildungs|tabellen)verzeichnis|register"
    r"|table des matières|sommaire|índice|contenido|indice|sommario|sumário", re.I)
_LEGAL = [re.compile(p, re.I) for p in (
    r"©|\(c\)\s*(?:19|20)\d\d|\bcopyright\b", r"all rights reserved|alle rechte vorbehalten|tous droits réservés|todos los derechos",
    r"\be?isbn\b", r"no part of this|kein teil (?:dieses|des) ", r"library of congress|deutsche nationalbibliothek|british library",
    r"first (?:published|edition|printing)|published by|erstausgabe|\b\d\. auflage", r"(?:cover|book|jacket) design|umschlaggestaltung")]
_ENTRY = re.compile(r"(?:\.\s?){4,}\s*\w*|(?:.*[\s.…])?\d{1,4}")   # a line of a table of contents: ends with its page


def _lines(text: str) -> list[str]:
    return [l.strip() for l in text.splitlines() if l.strip()]


def _plain(s: str) -> str:
    return re.sub(r"\W", "", s).casefold()


def _edges(lines: list[str]) -> list[int]:
    """Where the first and last few lines that aren't blank stand."""
    full = [i for i, l in enumerate(lines) if l.strip()]
    return sorted(set(full[:EDGE] + full[-EDGE:]))


def _keys(line: str, page: int) -> list[str]:
    """What two running heads have in common: the words, or the words around a number that counts the pages."""
    line = " ".join(line.casefold().split())
    if _CHAPTER.fullmatch(line):   # "Chapter 1", "Chapter 2" on pages in a row are headings, if these are short
        return [line]
    return [line] + [f"{line[:m.start()]}<{int(m[0]) - page}>{line[m.end():]}" for m in re.finditer(r"\d{1,5}", line)]


def strip_running_heads(pages: list[str], names=()) -> list[str]:
    """Drop page numbers, and lines at the top or bottom that come back on pages close to each other: three times, or
    twice for one of `names`, the chapters'. Such a name stays the first time: there it is the heading."""
    names = {" ".join(n.casefold().split()) for n in names}
    split = [p.strip().splitlines() for p in pages]
    seen = defaultdict(list)
    for n, lines in enumerate(split):
        for key in {k for i in _edges(lines) for k in _keys(lines[i], n)}:
            seen[key].append(n)
    drop = set()   # (key, page)
    for key, on in seen.items():
        run = [on[0]]
        for n in on[1:] + [len(pages) + GAP + 1]:
            if n - run[-1] <= GAP:
                run.append(n)
                continue
            if len(run) >= (2 if key in names else 3):
                heading = len(run) < len(pages) / 3 and "<" not in key
                drop.update((key, p) for p in run[heading:])
            run = [n]
    out = []
    for n, lines in enumerate(split):
        edges = _edges(lines)   # a number between other lines may be a chapter's: only the first and last are the page's
        gone = {i for i in edges if any((k, n) in drop for k in _keys(lines[i], n)) or i in (edges[0], edges[-1])
                and _PAGE_NUMBER.fullmatch(lines[i]) and not _ROMAN.fullmatch(lines[i].strip())}
        out.append("\n".join(l for i, l in enumerate(lines) if i not in gone).strip())
    return out


def strip_sources(parts: list[str]) -> list[str]:
    """Drop lines at the top or bottom that are only a web address ("Downloaded from example.com") if two or more
    pages or chapters have the same."""
    split = [p.splitlines() for p in parts]
    found = Counter(l for lines in split for l in {lines[i].strip().casefold() for i in _edges(lines)} if _ADDRESS.fullmatch(l))
    again = {l for l, n in found.items() if n > 1}
    return ["\n".join(l for i, l in enumerate(lines) if i not in set(_edges(lines)) or l.strip().casefold() not in again).strip()
            for lines in split] if again else parts


def _is_contents(text: str, names: set[str], goes_on: bool) -> bool:
    lines = _lines(text)
    if len(lines) < 3:
        return goes_on and bool(lines) and all(_ENTRY.fullmatch(l) for l in lines)
    entries = sum(bool(_ENTRY.fullmatch(l)) or _plain(re.sub(r"[\s.…]*\d*$", "", l)) in names for l in lines)
    headed = goes_on or any(_CONTENTS.fullmatch(l) for l in lines[:EDGE])
    dotted = sum(bool(re.search(r"(?:\.\s?){4,}|…{2,}", l)) for l in lines)
    named = sum(_plain(l) in names for l in lines)
    return headed and entries >= len(lines) / 2 or dotted >= max(3, len(lines) / 2) or named >= max(4, len(lines) * .7)


def is_front(text: str, title: str = "", book: str = "", names=()) -> bool:
    """Is this a page or chapter nobody wants read: title page, copyright page, table of contents? `title` is its
    own name, `book` that of the book, `names` those of all chapters."""
    lines, title = _lines(text), " ".join(title.split())
    if not lines:
        return False
    if _FRONT.fullmatch(title) and len(text) < SHORT:
        return True
    if _CONTENTS.fullmatch(title) and (len(text) < SHORT or sum(map(len, lines)) < 50 * len(lines)):
        return True
    if len(text) < 3000 and sum(bool(p.search(text)) for p in _LEGAL) >= 2:
        return True
    if _is_contents(text, {_plain(n) for n in names} - {""}, False):
        return True
    # The title page: a few words, the book's name among them, and no sentence
    return bool(_plain(book)) and _plain(book) in _plain(text) and len(text.split()) < 50 and not re.search(r"[a-zß-ÿ]{3}[.!?](?:\s|$)", text)


def drop_front_pages(pages: list[str], book: str, names=()) -> list[str]:
    """The pages, with those that only name or list the book emptied. Looks at the first third, up to 30."""
    end = min(30, -(-len(pages) // 3))
    out, contents, names = list(pages), False, {_plain(n) for n in names} - {""}
    for n, text in enumerate(pages[:end]):
        contents = _is_contents(text, names, contents)
        if contents or is_front(text, book=book, names=names):
            out[n] = ""
    return out if any(p.strip() for p in out) else pages


def drop_front_chapters(book: str, chapters: list[dict]) -> list[dict]:
    """Without the chapters that are no chapters, unless nothing would be left."""
    names = [c["title"] for c in chapters]
    return [c for c in chapters if not is_front(c["text"], c["title"], book, names)] or chapters
