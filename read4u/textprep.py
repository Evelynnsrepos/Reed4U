"""Turn raw text (selections, command output, PDF pages) into sentences that read naturally."""
import re

_ABBREV = {"e.g.": "for example", "i.e.": "that is", "etc.": "etcetera", "vs.": "versus",
           "Dr.": "Doctor", "Mr.": "Mister", "Mrs.": "Missus", "Ms.": "Miz", "St.": "Saint"}
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_SPLIT = re.compile(r"(?<=[.!?…])[\"')\]]*\s+(?=[\"'(\[]?[A-Z0-9ÄÖÜ])")
_MAX = 400  # characters per chunk; long run-ons are cut at commas so the voice starts quickly


def clean(text: str) -> str:
    text = _ANSI.sub("", text).replace("\r", "")
    text = re.sub(r"(?m)^[ \t]*(#{1,6}|>|[-*+])[ \t]+", "", text)  # Markdown headings, quotes, bullets
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)          # words hyphenated across lines (PDFs)
    text = re.sub(r"[ \t]*\n[ \t]*(?!\n)", " ", text)       # single newlines are line wraps
    text = re.sub(r"\n{2,}", "\n", text)                    # blank lines are paragraph breaks
    for short, long in _ABBREV.items():
        text = text.replace(short, long)
    text = re.sub(r"[*_`#>]{1,3}(?=\S)|(?<=\S)[*_`]{1,3}", "", text)  # Markdown marks
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def sentences(text: str) -> list[str]:
    out = []
    for para in clean(text).split("\n"):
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
