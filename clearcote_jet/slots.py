"""Goals with {{slots}}: one task written once and run with different values (an account per browser profile).

A goal such as "Log in as {{email}} with password {{password}}" is a template; `values` fill its slots. The model is
given the goal with the plain slots filled in (Jet only types words the goal contains) and every secret slot left as
its token, `{{password}}`: where the model chooses to type that token, the keys pressed are the secret's, and the
model, the trace, the result and a saved skill only ever hold the token. Every request to the model is also swept for
a secret's value (a page that echoes it back), see model.post_json.

A skill learned from a template is keyed on the template, not on the values, and keeps a typed value as its slot's
token, so the same skill replays for every set of values.
"""

import contextvars
import functools
import html
import json
import re

from . import totp

SLOT = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_.-]*)\s*\}\}")
# A value shorter than this is only swapped for its token where it is the whole text (a typed "1" is a slot; every
# "1" in a page line is not).
MIN_INSIDE = 3
# The secrets of the run in progress (value, token): model.post_json takes them out of every request.
SECRETS = contextvars.ContextVar("clearcote_jet_secrets", default=())


@functools.lru_cache(maxsize=64)
def written(value):
    """A pattern for `value` as it is and as pages, addresses and JSON write it, character by character: a site that
    puts its login form in the address shows "p&ss 1" as p%26ss+1 (and as p%2526ss%2B1 in an address inside that
    address), HTML writes p&amp;ss, JSON writes a quote as \\" and an o-umlaut as \\u00f6."""
    def hexed(s):  # hex digits in either case
        return "".join(f"[{c.lower()}{c.upper()}]" if c.isalpha() else c for c in s)

    def forms(c):
        try:
            octets = c.encode("utf-8")
        except UnicodeEncodeError:  # half of a surrogate pair
            return re.escape(c)
        ways = [re.escape(c), "".join(f"%(?:25)*{hexed(f'{b:02x}')}" for b in octets)]
        if c == " ":
            ways += [r"\+", "%(?:25)*2[bB]", "&nbsp;"]
        if html.escape(c) != c:
            ways.append(re.escape(html.escape(c)))
        if not c.isalnum() or ord(c) > 127:
            ways.append(rf"&#0*{ord(c)};|&#[xX]0*{hexed(f'{ord(c):x}')};")
        if (escaped := json.dumps(c)[1:-1]) != c:  # \\+: JSON inside JSON escapes the backslash again
            ways.append("".join(r"\\+u" + hexed(part) for part in escaped.split("\\u")[1:]) if "\\u" in escaped
                        else r"\\+" + re.escape(escaped[1:]))
        return "(?:" + "|".join(sorted(ways, key=len, reverse=True)) + ")"
    return re.compile("".join(forms(c) for c in value))


def hide(text, pairs):
    """`text` with every value of `pairs` ((value, token), ...) replaced by its token, however it is written there."""
    for value, tok in pairs:
        text = written(value).sub(lambda m, tok=tok: tok, text)
    return text


class MissingValue(Exception):
    """A slot the task needs has no value; str() is the slot's name."""


class WrongSite(Exception):
    """A secret kept for one website was about to be typed on another; str() says which and where."""


def token(name):
    return "{{" + name + "}}"


def slots(text):
    """The slot names in `text`, in order, each once."""
    return list(dict.fromkeys(SLOT.findall(text or "")))


def canonical(text):
    """The template with its tokens written one way: '{{ email }}' and '{{email}}' are the same slot."""
    return SLOT.sub(lambda m: token(m.group(1)), text or "")


class Values:
    """The values for one run of a template; the names in `secret` are never shown to the model or written down."""

    def __init__(self, values=None, secret=(), live=None, only_on=None):
        """live: {slot: 2FA secret} (totp.py). Such a slot's value is the code at the moment it is used, and it is
        always secret.
        only_on: {slot: [origin, ...]}: a secret that is typed on these websites and nowhere else (see fill)."""
        plain = {str(k): "" if v is None else str(v) for k, v in (values or {}).items()}
        self.live = {str(k): totp.parse(v) for k, v in (live or {}).items()}
        self.values = _LiveValues(plain, self.live)
        self.only_on = {str(k): frozenset(v) for k, v in (only_on or {}).items()}
        self.secret = {str(s) for s in secret or ()} | set(self.live) | set(self.only_on)

    def __bool__(self):
        return bool(self.values)

    def missing(self, names):
        return [n for n in names if n not in self.values]

    def for_model(self, template):
        """What the model is given: plain slots filled in, secret slots (and slots with no value) left as tokens."""
        return SLOT.sub(lambda m: self.values[m.group(1)] if m.group(1) in self.values and m.group(1) not in self.secret
                        else token(m.group(1)), template or "")

    def fill_static(self, text):
        """fill(), but a live slot's token stays: its code is worked out when it is typed (fill() then). So does that of a
        secret kept for one website: where it is typed is only known then."""
        if text is None or not (self.live or self.only_on):
            return self.fill(text)
        return SLOT.sub(lambda m: m.group(0) if m.group(1) in self.live or m.group(1) in self.only_on
                        else self.fill(m.group(0)), text)

    def sites(self, text):
        """The websites `text` may be typed on: None for anywhere, else a set of origins (empty: nowhere)."""
        kept = [self.only_on[n] for n in slots(text) if n in self.only_on]
        return frozenset.intersection(*kept) if kept else None

    def fill(self, text, at=()):
        """The keys to press for `text`: every token replaced by its value. MissingValue for a token with none.
        at: the origins of the page and of the frame it is typed in. WrongSite for a secret that is not kept for them, and
        for one used where nothing is typed (an address, a script)."""
        if text is None:
            return None
        allowed = self.sites(text)
        if allowed is not None and not (at and all(o in allowed for o in at)):
            names = ", ".join(token(n) for n in slots(text) if n in self.only_on)
            raise WrongSite(f"{names} is only typed on {', '.join(sorted(allowed)) or 'no website'}, not on "
                            + (", ".join(dict.fromkeys(str(o) for o in at)) or "an unknown page"))

        def value(m):
            if m.group(1) not in self.values:
                raise MissingValue(m.group(1))
            return self.values[m.group(1)]
        return SLOT.sub(value, text)

    def show(self, text):
        """`text` as a person may read it: plain tokens filled in, secret tokens kept."""
        if text is None:
            return None
        return SLOT.sub(lambda m: self.values[m.group(1)] if m.group(1) in self.values and m.group(1) not in self.secret
                        else m.group(0), text)

    def _pairs(self, names):
        pairs = [(v, token(n)) for n in names for v in (totp.around(self.live[n]) if n in self.live else
                                                         [self.values.get(n)]) if v]
        return sorted(pairs, key=lambda p: -len(p[0]))  # the longest first, so one value inside another stays whole

    def templatize(self, text, names):
        """`text` with the values of slots `names` written as their tokens: the whole text when it is one value,
        and any value of MIN_INSIDE characters or more inside it."""
        if not isinstance(text, str) or not text:
            return text
        pairs = self._pairs(names)
        for value, tok in pairs:
            if text == value:
                return tok
        for value, tok in pairs:
            if len(value) >= MIN_INSIDE:
                text = text.replace(value, tok)
        return text

    def mask(self, text):
        """`text` with every secret value replaced by its token, encoded ones too (see written): for anything that
        leaves the process."""
        if not isinstance(text, str) or not text:
            return text
        return hide(text, self._pairs(sorted(self.secret)))

    def secrets(self):
        return tuple(self._pairs(sorted(self.secret)))


class _LiveValues(dict):
    """Plain values, and live ones whose value is the 2FA code at the moment it is read."""

    def __init__(self, plain, live):
        super().__init__(plain)
        self.live = live
        for name in live:
            dict.__setitem__(self, name, "")

    def __getitem__(self, name):
        return totp.code(self.live[name]) if name in self.live else dict.__getitem__(self, name)

    def get(self, name, default=None):
        return self[name] if name in self else default


def each_string(obj, fn):
    """`obj` (dicts, lists, tuples of str and other values) with fn applied to every str in it, keys included."""
    if isinstance(obj, str):
        return fn(obj)
    if isinstance(obj, dict):
        return {each_string(k, fn): each_string(v, fn) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return type(obj)(each_string(v, fn) for v in obj)
    return obj


def redact(body, secrets=None):
    """A model request with every secret value of the run in progress written as its token (any depth, any field, and
    however the page or its address encodes it)."""
    secrets = SECRETS.get() if secrets is None else secrets
    if not secrets:
        return body
    return each_string(body, lambda s: hide(s, secrets))
