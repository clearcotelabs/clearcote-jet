"""What a date or time field stores ("2027-02-14", "19:30"), read from how a goal writes it ("14 February 2027",
"7:30 pm"). A native date field takes only its own format, whatever the page shows."""

import re
from datetime import date, timedelta

FORMATS = {"date": "YYYY-MM-DD", "time": "HH:MM", "datetime-local": "YYYY-MM-DDTHH:MM", "month": "YYYY-MM"}

# First letters that tell the months apart in English, Dutch, German, French and Spanish.
_MONTHS = (("jan", "ene"), ("feb", "fév", "fev"), ("mar", "maa", "mrt", "mär"), ("apr", "avr", "abr"),
           ("may", "mei", "mai"), ("jun", "juin"), ("jul", "juil"), ("aug", "aoû", "aou", "ago"), ("sep",),
           ("oct", "okt"), ("nov",), ("dec", "dez", "déc", "dic"))
_WORD = r"[^\W\d_]{3,}\.?"


def _month(word):
    low = word.lower()
    if low.startswith("juil"):  # before "jui(n)"
        return 7
    return next((i for i, starts in enumerate(_MONTHS, 1) if low.startswith(starts)), None)


def _date(text, month_first, today):
    """-> (date or None, the text without it)"""
    def made(match, y, m, d):
        try:
            y = int(y) if y else None
            if y is not None and y < 100:
                y += 2000
            found = date(y or today.year, int(m), int(d))
            if y is None and found < today:  # no year written: the next time that day comes round
                found = date(today.year + 1, int(m), int(d))
        except ValueError:
            return None, text
        return found, text[:match.start()] + " " + text[match.end():]

    if m := re.search(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?=\D|$)", text):
        return made(m, *m.groups())
    if m := re.search(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})\b", text):
        a, b, y = (int(g) for g in m.groups())
        # 14/02 can only be read one way; 03/04 is read the way the browser's own language writes it.
        day, month = (b, a) if b > 12 or (month_first and a <= 12) else (a, b)
        return made(m, y, month, day)
    for m in re.finditer(rf"\b(\d{{1,2}})(?:st|nd|rd|th|\.|º)?\s+(?:of\s+|de\s+)?({_WORD})(?:\s+de)?,?(?:\s+(\d{{4}}))?\b",
                         text, re.I):
        if month := _month(m.group(2)):
            return made(m, m.group(3), month, m.group(1))
    for m in re.finditer(rf"\b({_WORD})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?", text, re.I):
        if month := _month(m.group(1)):
            return made(m, m.group(3), month, m.group(2))
    for word, days in (("today", 0), ("tomorrow", 1)):
        if m := re.search(rf"\b{word}\b", text, re.I):
            return today + timedelta(days), text[:m.start()] + " " + text[m.end():]
    return None, text


def _time(text):
    m = re.search(r"(?<!\d)(\d{1,2})(?:[:.h](\d{2}))(?::\d{2})?\s*([ap])?\.?(?:m\b)?", text, re.I) or \
        re.search(r"(?<!\d)(\d{1,2})()\s*([ap])\.?m\b", text, re.I)
    if not m:
        return None
    hour, minute, half = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if half and not 1 <= hour <= 12:
        return None
    if half:
        hour = hour % 12 + (12 if half == "p" else 0)
    return f"{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else None


def field_value(kind, text, month_first=False, today=None):
    """The value a `kind` field (a FORMATS key) stores for `text`; None when the text does not say it in full."""
    text, today = (text or "").strip(), today or date.today()
    if kind == "time":
        return _time(text)
    if kind == "month":
        if m := re.fullmatch(r"(\d{4})-(\d{1,2})", text):
            return f"{m.group(1)}-{int(m.group(2)):02d}" if 1 <= int(m.group(2)) <= 12 else None
        if (m := re.fullmatch(rf"({_WORD})\s+(?:de\s+)?(\d{{4}})", text)) and (month := _month(m.group(1))):
            return f"{m.group(2)}-{month:02d}"
    day, rest = _date(text, month_first, today)
    if day is None:
        return None
    if kind == "month":
        return f"{day:%Y-%m}"
    if kind == "datetime-local":
        clock = _time(rest)
        return f"{day.isoformat()}T{clock}" if clock else None
    return day.isoformat()
