"""Values a goal asks Jet to make up itself ("register with random but unique credentials").

Made here, in code: a model asked for "a random name" says John Doe, johndoe@example.com every time (2027-01-02), which
is neither random nor unique. One person per run, so the name, the username and the address belong together and a field
that asks for the password again gets the same one. Phone numbers, addresses and the like are not made up: a made-up one
can be a real person's.
"""

import os
import secrets
import string

FIRST = ("Alex", "Robin", "Sam", "Noor", "Mila", "Jonas", "Lena", "Oskar", "Ines", "Tobias", "Freya", "Marek", "Elsa", "Ruben",
         "Nadia", "Pieter", "Clara", "Hugo", "Sofia", "Anton", "Maren", "Joris", "Lotte", "Emil", "Vera", "Kasper", "Ida", "Milan")
LAST = ("Verhoeven", "Lindqvist", "Marchetti", "Brandt", "Kowalczyk", "Jansen", "Moreau", "Nieminen", "Castell", "Hartmann",
        "Sorensen", "Vermeer", "Bianchi", "Keller", "Dubois", "Novak", "Eriksen", "Fontaine", "Rossi", "Bakker", "Lang", "Olsen")

# What the field question may choose from: kind -> how the decision model is told about it.
KINDS = {
    "email": "An email address (also one asked for again, to confirm it).",
    "password": "A password to choose (also one asked for again, to confirm it).",
    "username": "A username, login name, handle or nickname.",
    "first_name": "A first or given name only.",
    "last_name": "A last or family name only.",
    "full_name": "A person's whole name, or simply their name.",
}
SYMBOLS = "!@#%*-_+"


def email_domain():
    """Where made-up addresses live. example.com is reserved for this and reaches nobody; a site that mails a code needs a
    real mailbox: JET_MADE_UP_EMAIL_DOMAIN names a domain of the caller's own that receives everything."""
    return (os.environ.get("JET_MADE_UP_EMAIL_DOMAIN") or "example.com").strip().lstrip("@").lower()


def _password():
    sets = (string.ascii_lowercase, string.ascii_uppercase, string.digits, SYMBOLS)
    chars = [secrets.choice(s) for s in sets] + [secrets.choice("".join(sets)) for _ in range(12)]
    out = []
    while chars:
        out.append(chars.pop(secrets.randbelow(len(chars))))
    return "".join(out)


class MadeUp:
    """The made-up person of one run. `values` holds what was used, for the result: an account nobody can sign in to
    again is of no use."""

    def __init__(self):
        self.values = {}
        self._first, self._last = secrets.choice(FIRST), secrets.choice(LAST)
        self._tag = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(6))

    def value(self, kind):
        if kind not in self.values:
            first, last, tag = self._first, self._last, self._tag
            self.values[kind] = {
                "email": lambda: f"{first}.{last}.{tag}@{email_domain()}".lower(),
                "password": _password,
                "username": lambda: f"{first}{last}"[:14].lower() + tag,
                "first_name": lambda: first,
                "last_name": lambda: last,
                "full_name": lambda: f"{first} {last}",
            }[kind]()
        return self.values[kind]
