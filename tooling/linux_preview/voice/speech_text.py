"""GENESIS 1.2 lot V: text written for speech (French). Deterministic, no model.

What a TTS engine reads badly is rewritten the way a person says it: amounts, times, dates, percentages, common
abbreviations; Markdown, links, code and emoji are removed. The meaning is never changed: an unknown pattern is
left as it is.
"""
import re
import unicodedata

UNITS = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze",
         "treize", "quatorze", "quinze", "seize"]
TENS = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}
MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
          "novembre", "décembre"]
ABBREVIATIONS = {"M.": "Monsieur", "Mme": "Madame", "Mlle": "Mademoiselle", "Dr": "Docteur", "etc.": "et cetera",
                 "n°": "numéro", "N°": "numéro", "c.-à-d.": "c'est-à-dire", "p.": "page", "env.": "environ",
                 "TTC": "toutes taxes comprises", "HT": "hors taxes", "km/h": "kilomètres heure"}


def _below_100(n):
    if n <= 16:
        return UNITS[n]
    if n < 20:
        return "dix-" + UNITS[n - 10]
    tens, unit = divmod(n, 10)
    if tens in (7, 9):
        base = "soixante" if tens == 7 else "quatre-vingt"
        rest = n - (60 if tens == 7 else 80)
        return base + ("-et-" if rest == 11 and tens == 7 else "-") + _below_100(rest)
    if tens == 8:
        return "quatre-vingts" if unit == 0 else "quatre-vingt-" + UNITS[unit]
    word = TENS[tens]
    if unit == 0:
        return word
    return word + ("-et-un" if unit == 1 else "-" + UNITS[unit])


def _below_1000(n):
    hundreds, rest = divmod(n, 100)
    if hundreds == 0:
        return _below_100(rest)
    head = "cent" if hundreds == 1 else UNITS[hundreds] + "-cent" + ("s" if rest == 0 else "")
    return head if rest == 0 else head + "-" + _below_100(rest)


def number_words(n):
    """French cardinal (1990 spelling, hyphens), 0 <= n < 10**12."""
    if n < 0:
        return "moins " + number_words(-n)
    if n < 1000:
        return _below_1000(n)
    parts = []
    for value, singular, plural in ((10 ** 9, "milliard", "milliards"), (10 ** 6, "million", "millions")):
        q, n = divmod(n, value)
        if q:
            parts.append(f"{number_words(q)} {singular if q == 1 else plural}")
    q, n = divmod(n, 1000)
    if q:
        parts.append("mille" if q == 1 else _below_1000(q).removesuffix("s") + "-mille" if q < 1000 else "")
    if n:
        parts.append(_below_1000(n))
    return " ".join(p for p in parts if p)


def _int(text):
    return int(re.sub(r"[\s  .]", "", text))


def _money(m):
    euros = _int(m.group(1))
    cents = int((m.group(2) or "0").ljust(2, "0")[:2])
    words = f"{number_words(euros)} euro{'s' if euros > 1 else ''}"
    return words + (f" {number_words(cents)}" if cents else "")


def _time(m):
    h, mins = int(m.group(1)), int(m.group(2) or 0)
    if h > 23 or mins > 59:
        return m.group(0)
    words = f"{number_words(h)} heure{'s' if h > 1 else ''}"
    return words + (f" {number_words(mins)}" if mins else "")


def _date(m):
    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (1 <= d <= 31 and 1 <= mo <= 12):
        return m.group(0)
    return f"{'premier' if d == 1 else number_words(d)} {MONTHS[mo - 1]} {number_words(y)}"


def _decimal(m):
    return f"{number_words(_int(m.group(1)))} virgule {' '.join(number_words(int(c)) for c in m.group(2)) if m.group(2).startswith('0') else number_words(int(m.group(2)))}"


def strip_markup(text):
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"^\s{0,3}(#{1,6}|[-*•]|\d+[.)])\s+", "", text, flags=re.M)
    text = re.sub(r"(\*\*|__|\*|_)(.+?)\1", r"\2", text)
    text = "".join(c for c in text if unicodedata.category(c) not in ("So", "Cs", "Co") and c not in "‍️")
    return re.sub(r"[ \t]+", " ", text).strip()


NUM = r"(\d{1,3}(?:[\s  .]\d{3})+|\d+)"


def for_speech(text):
    text = strip_markup(text)
    text = re.sub(NUM + r"(?:,(\d{1,2}))?\s?(?:€|EUR|euros?)(?!\w)", _money, text)
    text = re.sub(r"\b(\d{1,2})\s?h(?:\s?(\d{2}))?\b", _time, text)   # no minutes: keep the next space
    text = re.sub(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", _date, text)
    text = re.sub(NUM + r"\s?%", lambda m: number_words(_int(m.group(1))) + " pour cent", text)
    text = re.sub(r"\b(\d+),(\d+)\b", _decimal, text)
    for short, long in ABBREVIATIONS.items():
        text = re.sub(r"(?<![\w])" + re.escape(short) + r"(?![\w])", long, text)
    text = re.sub(r"\b" + NUM + r"\b", lambda m: number_words(_int(m.group(1))), text)
    return re.sub(r"\s+", " ", text).strip()
