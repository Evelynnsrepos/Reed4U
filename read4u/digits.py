"""Numbers written out as words. The voices that clone lose their way in digits: VoxCPM2 leaves some out and makes up
others, and says nonsense when a sentence is nothing but "12."."""
import re

TO = {"en": "to", "de": "bis", "es": "a", "fr": "à", "it": "a", "pt": "a"}  # 18–25; also the languages this knows
PERCENT = {"en": "percent", "de": "Prozent", "es": "por ciento", "fr": "pour cent", "it": "per cento", "pt": "por cento"}
EQUALS = {"en": "equals", "de": "gleich", "es": "igual a", "fr": "égale", "it": "uguale a", "pt": "igual a"}
MONEY = {"en": {"$": ("dollar", "dollars"), "€": ("euro", "euros"), "£": ("pound", "pounds")},
         "de": {"$": ("Dollar", "Dollar"), "€": ("Euro", "Euro"), "£": ("Pfund", "Pfund")},
         "es": {"$": ("dólar", "dólares"), "€": ("euro", "euros"), "£": ("libra", "libras")},
         "fr": {"$": ("dollar", "dollars"), "€": ("euro", "euros"), "£": ("livre", "livres")},
         "it": {"$": ("dollaro", "dollari"), "€": ("euro", "euro"), "£": ("sterlina", "sterline")},
         "pt": {"$": ("dólar", "dólares"), "€": ("euro", "euros"), "£": ("libra", "libras")}}
ONE = {"de": "ein", "es": "un", "it": "un"}  # before a noun: ein Kind, not eins Kind
_LARGE = r"(?:\s(?:thousand|[mb]illion|trillion|Tausend|Milli(?:on|arde)(?:en)?|mill[oó]n(?:es)?|milliards?|millions?|milion[ei]|miliard[oi]|milh(?:ão|ões)|bilh(?:ão|ões))\b)?"
_ONE = r"\d{1,3}(?:[.,\u202f\u00a0]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"  # 1,204  1.204,50  3.5
# Not inside words, addresses, times, dates like 2020-01-02 and version numbers: MP3, H2O, 10:30, 1.2.3
_NUMBER = re.compile(rf"(?<![\w.,:/@#_\\])(?<!\w[-–])(?<!\d[-–] )([$€£]?)({_ONE})(?:\s?[-–]\s?({_ONE}))?(?![\w:/@\\]|[-–.,]\d|\s?[-–]\d)"
                     rf"({_LARGE})(?:\s?([%$€£]))?")
_ORDINAL = re.compile(r"(?<![\w.,-])(\d{1,3}(?:,\d{3})*)(?:st|nd|rd|th)\b")
_DECADE = re.compile(r"(?<![\w.,-])(\d{4})(?:['’]?s)\b")
_DE_ORDINAL = re.compile(r"(?i)(\b(?:der|die|das)\s)?(?<![\w.,-])(\d{1,2})\.(?=\s(?:Januar|Jänner|Februar|März|April|Mai|Juni|Juli|"
                         r"August|September|Oktober|November|Dezember|Jahrhundert|Jahrtausend|Kapitel|Geburtstag|Lebensjahr|Mal)\w*)")


def _words(n: str, lang: str, to: str = "cardinal") -> str:
    from num2words import num2words
    if len(n) > 1 and n[0] == "0" and n.isdigit() or len(n) > 12 and n.isdigit():  # 007, an ISBN
        return " ".join(num2words(int(d), lang=lang) for d in n)
    value, year = n, len(n) == 4 and n.isdigit() and ("1100" <= n <= "1999" or lang == "en" and "2000" <= n <= "2099")
    if m := re.fullmatch(r"(\d{1,3}(?:[.,\u202f\u00a0]\d{3})+)([.,]\d+)?", n):
        point = "." if lang == "en" else ","
        if point not in m[1] and m[2] != point:  # else "3,500" in German: three and a half
            value = re.sub(r"\D", "", m[1]) + (m[2] or "").replace(",", ".")
    value = value.replace(",", ".")
    if to == "cardinal" and year:
        to = "year"
    return num2words(float(value) if "." in value else int(value), lang=lang, to=to)


def spoken(sentence: str, lang: str, sayings=()) -> str:
    """The sentence with its numbers as words, in the languages this knows. Numbers in `sayings` are the user's."""
    if lang not in TO or not re.search(r"\d", sentence) or any(re.search(r"\d", k) and k in sentence for k in sayings):
        return sentence

    def number(m):
        before, n, until, large, after = m.groups()
        if until and len(n) != len(until) and max(len(n), len(until)) > 3 and len(n) < 4:
            return m[0]  # 555-1234 is no range
        sign = before or after
        if sign in MONEY[lang] and not (until or large) and (cents := re.fullmatch(r"(\d+)[.,](\d\d)", n)):
            return f"{_words(cents[1], lang)} {MONEY[lang][sign][cents[1] != '1']}" + (f" {_words(cents[2], lang)}" if cents[2] != "00" else "")
        noun = sign or re.match(r"\s[^\W\d]", m.string[m.end():])
        said = (ONE.get(lang, _words(n, lang)) if n == "1" and noun and not until else _words(n, lang)) + (f" {TO[lang]} {_words(until, lang)}" if until else "") + (large or "")
        if sign == "%":
            return f"{said} {PERCENT[lang]}"
        return f"{said} {MONEY[lang][sign][n != '1' or bool(until or large)]}" if sign else said
    if lang == "en":
        sentence = _ORDINAL.sub(lambda m: _words(m[1].replace(",", ""), lang, "ordinal"), sentence)
        sentence = _DECADE.sub(lambda m: re.sub("y$", "ie", _words(m[1], lang)) + "s", sentence)
    if lang == "de":  # am dritten Oktober, but der dritte Oktober
        sentence = _DE_ORDINAL.sub(lambda m: (m[1] or "") + _words(m[2], lang, "ordinal") + ("" if m[1] else "n"), sentence)
    sentence = re.sub(r"\s=\s(?=\d)", f" {EQUALS[lang]} ", sentence)
    said = _NUMBER.sub(number, sentence)
    return said[:1].upper() + said[1:] if sentence[:1].isdigit() else said
