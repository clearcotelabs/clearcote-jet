"""Goals that pick by rank ("the cheapest", "the newest", "the best rated"): the list is sorted here, in code.

The decision model sees one screen at a time, so in a longer list it opened items one by one to compare them, and on the
right item's own page nothing showed that it was the right one: it went on, or ended blocked with the job done
(2026-12-31: the cheapest of 12 tents, and of 11 travel books). It gets the first few of the sorted list as a fact
instead, and keeps it on the pages after. The choice stays with the model: a goal may ask for more ("the cheapest blue
mug in stock").
"""

import re
from datetime import date

_ASKS = (
    ("price", False, r"cheapest|least expensive|lowest[- ]priced?|lowest price|goedkoopste?|billigste[nrs]?|günstigste[nrs]?|moins ch[eè]re?|m[aá]s barat[oa]"),
    ("price", True, r"most expensive|priciest|highest[- ]priced?|highest price|duurste|teuerste[nrs]?|plus ch[eè]re?|m[aá]s car[oa]"),
    ("rating", True, r"(?:best|highest|top)[- ]rated|(?:best|highest) (?:\w+ )?(?:rating|score)|best beoordeelde?"),
    ("date", True, r"newest|latest|most recent|nieuwste|meest recente|neueste[nrs]?"),
    ("date", False, r"oldest|earliest|oudste|älteste[nrs]?"),
)
_CUR = r"[$€£¥₹₽₺₩]|\b(?:eur|usd|gbp|chf|pln|zł|sek|nok|dkk|czk|inr|jpy|aud|cad)\b"
_NUM = r"\d[\d.,'\u00a0 ]*\d|\d"
_PRICE = re.compile(rf"({_CUR})\s?({_NUM})|({_NUM})\s?({_CUR})", re.I)
_RATING = re.compile(r"(\d(?:[.,]\d+)?)\s*(?:/\s*(?:5|10)\b|out of (?:5|10)\b|stars?\b|★)", re.I)
_MONTHS = {m: i for i, names in enumerate((
    "jan january januari januar", "feb february februari februar", "mar march maart märz mrt", "apr april", "may mei mai",
    "jun june juni", "jul july juli", "aug august augustus", "sep sept september", "oct october oktober okt",
    "nov november", "dec december dezember dez"), 1) for m in names.split()}
_ISO = re.compile(r"\b(\d{4})-(\d\d)-(\d\d)\b")
_DMY = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th|\.)?\s+([a-zä]+)\.?,?\s+(\d{4})\b", re.I)
_MDY = re.compile(r"\b([a-zä]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", re.I)
SHOWN = 5


def ranks_by(goal):
    """What a goal ranks by: (kind, highest first), or None. Two different rankings in one goal are left to the model."""
    found = {(kind, top) for kind, top, words in _ASKS if re.search(rf"\b(?:{words})\b", goal or "", re.I)}
    return found.pop() if len(found) == 1 else None


def number(s):
    """"1.299,00", "1,299.00", "1 299", "989,50" as a number."""
    s = re.sub(r"[\s\u00a0']", "", s)
    cut = max(s.rfind("."), s.rfind(","))
    if cut >= 0 and len(s) - cut - 1 != 3:
        return float(re.sub(r"[.,]", "", s[:cut]) + "." + s[cut + 1:])
    return float(re.sub(r"[.,]", "", s))


def _date(text):
    try:
        if m := _ISO.search(text):
            return date(*map(int, m.groups())), m.group(0)
        for m in _DMY.finditer(text):
            if month := _MONTHS.get(m.group(2).lower()):
                return date(int(m.group(3)), month, int(m.group(1))), m.group(0)
        for m in _MDY.finditer(text):
            if month := _MONTHS.get(m.group(1).lower()):
                return date(int(m.group(3)), month, int(m.group(2))), m.group(0)
    except ValueError:
        pass
    return None


def value(kind, text):
    """(what to sort by, as written, unit) from a row's text, or None."""
    if kind == "price":
        m = _PRICE.search(text)
        return m and (number(m.group(2) or m.group(3)), m.group(0).strip(), (m.group(1) or m.group(4)).lower())
    if kind == "rating":
        m = _RATING.search(text)
        return m and (float(m.group(1).replace(",", ".")), m.group(0).strip(), "")
    got = _date(text)
    return got and (*got, "")


def ranking(goal, groups):
    """The order of the first group of rows that can be sorted: (one line, the first names in it), or None."""
    ask = ranks_by(goal)
    return next(filter(None, (_sorted(rows, *ask) for rows in groups)), None) if ask else None


def _sorted(rows, kind, top):
    """One line, only where nearly every row has a value, all in one unit."""
    got = [(v, r["name"]) for r in rows if r.get("name") and (v := value(kind, r["text"]))]
    if len(got) < 3 or len(got) < 0.8 * len(rows) or len({v[2] for v, _ in got}) > 1:
        return None
    got.sort(key=lambda g: g[0][0], reverse=top)
    order = {"price": ("lowest price first", "highest price first"), "rating": ("", "best rating first"),
             "date": ("oldest first", "newest first")}[kind][top]
    first = got[:SHOWN]
    return f"{len(rows)} items, {order}: " + "; ".join(f"{name} ({v[1]})" for v, name in first), [name for _, name in first]


def same_item(label, names):
    """Which of `names` a clicked control stands for: the same text, or one cut short ("The Road to Little ...")."""
    said = " ".join((label or "").lower().split()).rstrip(". …")
    for name in names:
        full = " ".join(name.lower().split())
        if said and (said == full or (min(len(said), len(full)) >= 8 and (full.startswith(said) or said.startswith(full)))):
            return name
    return None
