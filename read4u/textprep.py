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


def language(text: str) -> str:
    """"de" or "en", by counting common words in the first few thousand characters."""
    sample = text[:4000]
    return "de" if len(_DE.findall(sample)) > len(_EN.findall(sample)) else "en"


def clean(text: str, lang: str = "en") -> str:
    text = _ANSI.sub("", text).replace("\r", "")
    text = re.sub(r"(?m)^[ \t]*(#{1,6}|>|[-*+])[ \t]+", "", text)  # Markdown headings, quotes, bullets
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)          # words hyphenated across lines (PDFs)
    text = re.sub(r"[ \t]*\n[ \t]*(?!\n)", " ", text)       # single newlines are line wraps
    text = re.sub(r"\n{2,}", "\n", text)                    # blank lines are paragraph breaks
    for short, long in _ABBREV.get(lang, {}).items():
        text = re.sub(rf"(?<!\w){re.escape(short)}", long, text)  # whole words only: not the "ca." in "Mallorca."
    if lang == "de":
        text = re.sub(r"\bS\.\s?(?=\d)", "Seite ", text)
    text = re.sub(r"[*_`#>]{1,3}(?=\S)|(?<=\S)[*_`]{1,3}", "", text)  # Markdown marks
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def sentences(text: str, lang: str | None = None) -> list[str]:
    out = []
    for para in clean(text, lang or language(text)).split("\n"):
        for s in _SPLIT.split(para.strip()):
            s = s.strip()
            while len(s) > _MAX:
                cut = s.rfind(",", 0, _MAX)
                if cut <= 0:
                    cut = s.rfind(" ", 0, _MAX)
                cut = cut + 1 if cut > 0 else _MAX
                out.append(s[:cut].strip())
                s = s[cut:].strip()
            if re.search(r"\w", s):
                out.append(s)
    return out
