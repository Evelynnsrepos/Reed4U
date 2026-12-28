"""Turn raw text (selections, command output, PDF pages) into sentences that read naturally."""
import re

_ABBREV = {
    "en": {"e.g.": "for example", "i.e.": "that is", "etc.": "etcetera", "vs.": "versus",
           "Dr.": "Doctor", "Mr.": "Mister", "Mrs.": "Missus", "Ms.": "Miz", "St.": "Saint"},
    "de": {"z. B.": "zum Beispiel", "z.B.": "zum Beispiel", "d. h.": "das heißt", "d.h.": "das heißt",
           "u. a.": "unter anderem", "u.a.": "unter anderem", "usw.": "und so weiter", "bzw.": "beziehungsweise",
           "ca.": "circa", "evtl.": "eventuell", "ggf.": "gegebenenfalls", "vgl.": "vergleiche",
           "Nr.": "Nummer", "Str.": "Straße", "Hr.": "Herr", "Fr.": "Frau", "Dr.": "Doktor"},
    "es": {"Sr.": "Señor", "Sra.": "Señora", "Dr.": "Doctor", "Dra.": "Doctora", "Ud.": "usted", "Uds.": "ustedes",
           "p. ej.": "por ejemplo", "EE. UU.": "Estados Unidos", "etc.": "etcétera"},
    "fr": {"M.": "Monsieur", "MM.": "Messieurs", "Dr.": "Docteur", "p. ex.": "par exemple", "c.-à-d.": "c'est-à-dire", "etc.": "et cetera"},
    "it": {"Sig.": "Signor", "Sig.ra": "Signora", "Dott.": "Dottor", "p. es.": "per esempio", "ecc.": "eccetera"},
    "pt": {"Sr.": "Senhor", "Sra.": "Senhora", "Dr.": "Doutor", "Dra.": "Doutora", "p. ex.": "por exemplo", "etc.": "etcétera"},
}
_BEFORE_NUMBER = {"p": "page", "pp": "pages", "vol": "volume", "ch": "chapter", "fig": "figure"}
# Common words and letters of each language; the one with the most of them wins, English in a tie. Words that are
# English as well (a, as, no, do, come) or turn up in code and addresses (os, e, com) count for English or nobody.
# "in" and "was" are as common in German, so they count for nobody: chat messages are short.
_COMMON = {
    "en": r"\b(the|and|is|not|of|to|that|it|with|for|you|on|are|this|be|have|he|she|a|as|at|do|no|but)\b",
    "de": r"\b(der|die|das|und|ist|nicht|ich|ein|eine|mit|auf|für|sich|auch|dem|den|von|zu|wir|sie|es"
          r"|du|mir|mich|dir|dich|uns|ihr|bin|bist|sind|hast|habe|haben|kann|kannst|muss|wird|einen|einem|einer|kein|keine"
          r"|im|zum|zur|vom|bei|nach|aus|dass|weil|wenn|aber|oder|wie|noch|schon|jetzt|mal|nur|sehr|heute|gerade|ja|nein|hab|wo|warum)\b|[äöüß]",
    "es": r"\b(el|la|los|las|y|es|que|en|un|una|con|para|por|se|del|al|lo|su|como|pero|más|está)\b|[ñ¿¡]",
    "fr": r"\b(le|la|les|et|est|pas|que|en|un|une|avec|pour|par|se|du|des|au|ce|il|elle|nous|vous|je|dans|sur|qui)\b|[êœ]",
    "it": r"\b(il|la|gli|è|non|che|un|una|con|per|si|del|della|di|lo|sono|anche|ma|più|questo|nel)\b",
    "pt": r"\b(o|é|não|que|em|um|uma|para|por|se|da|dos|ao|na|mais|você|como|mas)\b|[ãõ]",
}
_COMMON = {lang: re.compile(words, re.I) for lang, words in _COMMON.items()}
_CJK, _KANA, _HINDI = r"\u3040-\u30ff\u3400-\u9fff", re.compile(r"[\u3040-\u30ff]"), re.compile(r"[\u0900-\u097f]")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# "3. Oktober": a one- or two-digit number and a dot is an ordinal, not a sentence end
_SPLIT = re.compile(r"(?<=[.!?…])(?<!\b\d\.)(?<!\b\d\d\.)[\"')\]]*\s+(?=[\"'(\[¿¡«„“]*[A-Z0-9À-ÖØ-Þ" + _CJK + r"\u0900-\u097f])"
                    r"|(?<=[。！？।॥])[」』”’）\s]*")  # Chinese, Japanese and Hindi: no space needed, no capitals
_MAX = 400  # characters per chunk; long run-ons are cut at commas so the voice starts quickly
_MAX_BY_LANG = {"zh": 110, "ja": 170, "hi": 300}  # Kokoro cuts off after 510 sounds, and these say more per character
# Silence after a sentence, in seconds, by how it ends: roughly what audiobook narrators leave.
_PAUSE = [("…", .6), ("...", .6), ("?", .4), ("!", .4), (".", .35), ("。", .35), ("？", .4), ("！", .4), ("।", .35), (":", .3), (";", .3), ("—", .3), ("–", .3)]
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
    """"en", "de", "es", "fr", "it", "pt", "hi", "ja" or "zh", going by the first few thousand characters."""
    sample = text[:4000]
    letters = len(re.findall(r"[^\W\d_]", sample))
    asian, hindi = len(re.findall(f"[{_CJK}]", sample)), len(_HINDI.findall(sample))
    if asian * 4 > letters:  # one of these characters says as much as several letters
        return "ja" if len(_KANA.findall(sample)) * 20 > asian else "zh"
    if hindi * 2 > letters:
        return "hi"
    count = {lang: len(words.findall(sample)) for lang, words in _COMMON.items()}
    best = max(count, key=count.get)  # the first of equals
    # German with English phrases in it stays German: that voice can say both. "die" is an English word as well
    if best == "en" and count["en"] <= 4 * sum(w.lower() != "die" for w in _COMMON["de"].findall(sample)) > 4:
        return "de"
    return best if best in ("en", "de") or count[best] > 1 else "en"  # one "la" or "a" doesn't make it Spanish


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
    text = re.sub(f"(?<=[{_CJK}，、])\n(?=[{_CJK}])", "", text)  # no spaces between words there
    text = re.sub(r"[ \t]*\n[ \t]*(?!\n)", " ", text)       # single newlines are line wraps
    text = re.sub(r"\n{2,}", "\n", text)                    # blank lines are paragraph breaks
    for short, long in _ABBREV.get(lang, {}).items():
        text = re.sub(rf"(?<!\w){re.escape(short)}", long, text)  # whole words only: not the "ca." in "Mallorca."
    if lang == "de":
        text = re.sub(r"\bS\.\s?(?=\d)", "Seite ", text)
    if lang == "en":  # else "p. 12." ends a sentence, and "12." is one of its own
        text = re.sub(r"\b(pp?|vol|ch|fig)\.\s?(?=\d)", lambda m: _BEFORE_NUMBER[m[1].lower()] + " ", text, flags=re.I)
    text = re.sub(r"[*_`#>]{1,3}(?=\S)|(?<=\S)[*_`]{1,3}", "", text)  # Markdown marks
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def script(text: str, lang: str | None = None, skip=(), longest: int = _MAX) -> list[tuple[str, float]]:
    """Sentences, each with the pause to leave after it: longer after paragraphs and headings."""
    out, lang = [], lang or language(text)
    longest = min(longest, _MAX_BY_LANG.get(lang, _MAX))
    for para in clean(text, lang, skip).split("\n"):
        heading = para.endswith("\u2063")  # invisible separator: clean() marked it as a heading
        start = len(out)
        for s in _SPLIT.split(para.replace("\u2063", "").strip()):
            s = s.strip()
            while len(s) > longest:
                cut = max(s.rfind(comma, 0, longest) for comma in ",，、")
                if cut <= 0:
                    cut = s.rfind(" ", 0, longest)
                cut = cut + 1 if cut > 0 else longest
                out.append((s[:cut].strip(), COMMA))
                s = s[cut:].strip()
            if re.search(r"\w", s):
                end = s.rstrip("\"'»«“”„’)] 」』）")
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


def respell(sentence: str, sayings: dict[str, str]) -> tuple[str, list[tuple[int, int, bool]]]:
    """Words replaced by how to say them ([say] in config.toml). A key in small letters fits any case, one with
    capitals only itself. Also where each piece came from, for `came_from`.
    shortcut: whole words between spaces only, so no parts of Chinese or Japanese sentences."""
    if not sayings:
        return sentence, [(0, 0, False)]
    keys = "|".join(re.escape(k) for k in sorted(sayings, key=len, reverse=True))
    out, pieces, last = "", [(0, 0, False)], 0
    for m in re.finditer(rf"(?<!\w)(?:{keys})(?!\w)", sentence, re.I):
        spoken = sayings.get(m[0], sayings.get(m[0].lower()))
        if spoken is None:
            continue
        out += sentence[last:m.start()]
        pieces.append((len(out), m.start(), True))
        out += spoken
        pieces.append((len(out), m.end(), False))
        last = m.end()
    return out + sentence[last:], pieces


def came_from(at: int, pieces) -> int:
    """A position in the respelled sentence -> in the sentence as written."""
    new, old, replaced = next(p for p in reversed(pieces) if p[0] <= at)
    return old if replaced else old + at - new
