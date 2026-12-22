"""Turn raw text (selections, command output, PDF pages) into sentences that read naturally."""
import re

_ABBREV = {
    "en": {"e.g.": "for example", "i.e.": "that is", "etc.": "etcetera", "vs.": "versus",
           "Dr.": "Doctor", "Mr.": "Mister", "Mrs.": "Missus", "Ms.": "Miz", "St.": "Saint"},
    "de": {"z. B.": "zum Beispiel", "z.B.": "zum Beispiel", "d. h.": "das heißt", "d.h.": "das heißt",
           "u. a.": "unter anderem", "u.a.": "unter anderem", "usw.": "und so weiter", "bzw.": "beziehungsweise",
           "ca.": "circa", "evtl.": "eventuell", "ggf.": "gegebenenfalls", "vgl.": "vergleiche",
           "Nr.": "Nummer", "Str.": "Straße", "Hr.": "Herr", "Fr.": "Frau", "Dr.": "Doktor"},
}
_DE = re.compile(r"\b(der|die|das|und|ist|nicht|ich|ein|eine|mit|auf|für|sich|auch|dem|den|von|zu|wir|sie|es)\b|[äöüß]", re.I)
_EN = re.compile(r"\b(the|and|is|not|of|to|in|that|it|with|for|you|was|on|are|this|be|have|he|she)\b", re.I)
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# "3. Oktober": a one- or two-digit number and a dot is an ordinal, not a sentence end
_SPLIT = re.compile(r"(?<=[.!?…])(?<!\b\d\.)(?<!\b\d\d\.)[\"')\]]*\s+(?=[\"'(\[]?[A-Z0-9ÄÖÜ])")
_MAX = 400  # characters per chunk; long run-ons are cut at commas so the voice starts quickly
# Silence after a sentence, in seconds, by how it ends: roughly what audiobook narrators leave.
_PAUSE = [("…", .6), ("...", .6), ("?", .4), ("!", .4), (".", .35), (":", .3), (";", .3), ("—", .3), ("–", .3)]
COMMA, PARAGRAPH, HEADING = .12, .8, 1.2   # a long sentence cut at a comma, end of paragraph, after a heading
# A heading: a short line without end punctuation that stands alone, after a sentence end or a blank line.
# shortcut: a short wrapped line that starts right after a sentence end also matches; PDF layout (font size) would tell.
_HEADING = re.compile(r"(?m)(?:\A|(?<=[.!?…:\"”»]\n)|(?<=\n\n))[ \t]*([^\n.!?…;,]{1,50}?)[ \t]*\n(?=\s*[\"„“«(\[]?[A-ZÄÖÜ0-9])")


# What `skip` in config.toml can leave out. The lengths keep a stray bracket from swallowing a page.
SKIP = {
    "urls": re.compile(r"(?:https?://|www\.)[^\s<>\"]*[^\s<>\".,;:!?)\]}']"),
    "citations": re.compile(r"\[\d+(?:\s*[,;–-]\s*\d+){0,20}\]"  # [12], [3, 5-7], (Smith, 2020; Lee et al., 2021, p. 4)
                            r"|\([^()\d]{2,200}?(?:,|et al\.?|&)\s*(?:1[89]|20)\d\d[a-z]?(?:[,;:][^()]{0,200})?\)"),
    "brackets": re.compile(r"\([^()]{0,400}\)|\[[^\[\]]{0,400}\]"),
}
MADE_UP = re.compile(r"Start|Pages \d+-\d+")  # chapter titles `extract` made up, not the book's: never read aloud


def language(text: str) -> str:
    """"de" or "en", by counting common words in the first few thousand characters."""
    sample = text[:4000]
    return "de" if len(_DE.findall(sample)) > len(_EN.findall(sample)) else "en"


def clean(text: str, lang: str = "en", skip=()) -> str:
    text = _ANSI.sub("", text).replace("\r", "")
    for what in SKIP:
        if what in skip:
            text = SKIP[what].sub("", text)
    if skip:
        text = re.sub(r"(?<=\S)[ \t]+(?=[.,;:!?](?:\s|$))|\(\s*\)", "", text)  # "word ." and "()" left behind
    text = re.sub(r"(?m)^[ \t]*(#{1,6}|>|[-*+])[ \t]+", "", text)  # Markdown headings, quotes, bullets
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)          # words hyphenated across lines (PDFs)
    text = _HEADING.sub(lambda m: f"\n\n{m.group(1)}\u2063\n\n", text)  # headings: own paragraph, marked
    text = re.sub(r"[ \t]*\n[ \t]*(?!\n)", " ", text)       # single newlines are line wraps
    text = re.sub(r"\n{2,}", "\n", text)                    # blank lines are paragraph breaks
    for short, long in _ABBREV.get(lang, {}).items():
        text = re.sub(rf"(?<!\w){re.escape(short)}", long, text)  # whole words only: not the "ca." in "Mallorca."
    if lang == "de":
        text = re.sub(r"\bS\.\s?(?=\d)", "Seite ", text)
    text = re.sub(r"[*_`#>]{1,3}(?=\S)|(?<=\S)[*_`]{1,3}", "", text)  # Markdown marks
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def script(text: str, lang: str | None = None, skip=()) -> list[tuple[str, float]]:
    """Sentences, each with the pause to leave after it: longer after paragraphs and headings."""
    out = []
    for para in clean(text, lang or language(text), skip).split("\n"):
        heading = para.endswith("\u2063")  # invisible separator: clean() marked it as a heading
        start = len(out)
        for s in _SPLIT.split(para.replace("\u2063", "").strip()):
            s = s.strip()
            while len(s) > _MAX:
                cut = s.rfind(",", 0, _MAX)
                if cut <= 0:
                    cut = s.rfind(" ", 0, _MAX)
                cut = cut + 1 if cut > 0 else _MAX
                out.append((s[:cut].strip(), COMMA))
                s = s[cut:].strip()
            if re.search(r"\w", s):
                end = s.rstrip("\"'»«“”„’)] ")
                out.append((s, next((p for mark, p in _PAUSE if end.endswith(mark)), .25)))
        if len(out) > start:
            out[-1] = (out[-1][0], HEADING if heading else max(out[-1][1], PARAGRAPH))
    return out


def sentences(text: str, lang: str | None = None, skip=()) -> list[str]:
    return [s for s, _ in script(text, lang, skip)]


def chapter(title: str, text: str, lang: str, skip=()) -> tuple[str, list[tuple[str, float]]]:
    """(the title to read aloud or "", the script), without reading a title twice that also starts the text."""
    lines = script(text, lang, skip)
    if not title or MADE_UP.fullmatch(title):
        return "", lines

    def plain(s):
        return re.sub(r"\W", "", s).lower()
    return title, lines[1:] if lines and plain(lines[0][0]) == plain(title) else lines
