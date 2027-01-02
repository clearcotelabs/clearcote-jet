"""Describing what a step did, so it can be found again; and the word lists the loop and the replay share."""

import re
from difflib import SequenceMatcher
from urllib.parse import urlsplit

# Clicks that cannot be taken back: sending, buying, booking, deleting, signing up, ending something. With `confirm`, the
# loop stops before one of these and asks. Search, filter and navigation buttons are not on the list. A word that is
# harmless alone needs what it acts on: "Cancel" closes a dialog, "Cancel subscription" does not.
_THING = (r"(?:\w+\s+){0,3}(?:subscriptions?|orders?|bookings?|reservations?|memberships?|plans?|accounts?|appointments?|"
          r"applications?|payments?|trial|service|contracts?|policy|tickets?|profile|data|passwords?|keys?|tokens?|"
          r"access|users?|members?)\b")
_WORDS = [
    # English
    r"send|submit|post|(?:un)?publish|book|reserve|order(?!\s+by\b)|buy|purchase|pay|payment|checkout|check out|place order|confirm|"
    r"delete|remove|unsubscribe|subscribe|sign up|register|donate|transfer|withdraw(?:al)?|empty (?:trash|bin|cart)|drop (?:table|database)|erase|wipe|destroy|deactivate|"
    r"terminate|revoke|refund|approve|authori[sz]e|deploy|merge|reply|invite|bid|sell|renew|finish",
    rf"(?:cancel|close|end|disable|reset|discard|block|ban|suspend|create|stop)\s+{_THING}",
    r"apply (?:now|for|to)|accept (?:the |this |your )?(?:offer|quote|invitation|contract|proposal|bid|job)|"
    r"sign (?:the |this |your )?(?:contract|document|agreement|now|and)|upgrade (?:now|plan|to)|leave (?:the |this )?"
    r"(?:group|team|channel|server|organi[sz]ation|workspace)|yes,? (?:i['’]?m sure|i am sure|delete|cancel|remove|continue|proceed|do it|close)",
    # Dutch
    r"verzend(?:en)?|verstu(?:ur|ren)|bestel(?:len|ling plaatsen)?|plaats (?:je |uw |de )?bestelling|betaal|betalen|"
    r"afrekenen|(?<!te )koop(?: nu| direct)?|kopen|boeken|boek (?:nu|direct|een|je|uw)|reserveer|reserveren|"
    r"verwijder(?:en)?|bevestig(?:en)?|opzeggen|annuleer|annuleren|publiceer|publiceren|inschrijven|abonneren|stopzetten|(?:reactie|bericht|bod) plaatsen|"
    r"account (?:sluiten|opheffen)|overmaken",
    # German
    r"senden|absenden|abschicken|kaufen|bezahlen|buchen|löschen|kündigen|bestellen|bestellung aufgeben|bestätigen|reservieren|"
    r"entfernen|stornieren|überweisen|veröffentlichen|registrieren|abonnieren|beantragen|konto (?:schließen|auflösen)",
    # French
    r"envoyer|acheter|payer|réserver|supprimer|résilier|commander|passer (?:la |ma )?commande|valider|confirmer|publier|retirer|effacer|"
    r"s['’]inscrire|s['’]abonner|rembourser|annuler (?:ma|la|mon|le|l['’])\s*\w+|fermer (?:mon|le) compte",
    # Spanish, Portuguese
    r"enviar|comprar|pagar|reservar|eliminar|confirmar|borrar|publicar|suscribir(?:se|me)?|darse de baja|"
    r"(?:realizar|hacer|finalizar|tramitar) (?:el )?(?:pedido|compra|pago)|cancelar (?:mi |la |el |a |o |minha )?(?:suscripción|"
    r"pedido|reserva|cuenta|assinatura|conta)|transferir|excluir|apagar|remover|encomendar|assinar",
    # Italian
    r"invia|acquista|paga|prenota|elimina|ordina(?! per\b)|conferma|cancella|pubblica|iscriviti|disdici|rimuovi|compra",
    # Polish
    r"kup(?:ić|uję)?|usuń|wyślij|zamawiam|zamów|zapłać|płacę|potwierdź|potwierdzam|opublikuj|zarezerwuj",
    # Swedish, Danish, Norwegian
    r"skicka|köp|betala|beställ|radera|ta bort|bekräfta|boka|send|køb|kjøp|betal|bestil|bestill|slet|slett|bekræft|bekreft",
    # Turkish
    r"satın al|sil|gönder|öde|onayla|sipariş ver",
    # Russian, Ukrainian
    r"удалить|оплатить|купить|заказать|оформить заказ|отправить|подтвердить|забронировать|опубликовать|"
    r"отменить (?:заказ|подписку|бронь)|видалити|сплатити|купити|замовити|надіслати|підтвердити",
    # Arabic
    r"حذف|إرسال|شراء|ادفع|دفع|تأكيد|حجز|اشترك",
]
# Chinese, Japanese and Korean write no spaces between words, so there is no word edge to look for.
_NO_EDGES = (r"削除|送信|注文(?!履歴|一覧|詳細)|購入(?!履歴)|予約(?!一覧|履歴|状況)|支払|確定|退会|解約|申し込|申込|投稿(?!一覧)|公開|"
             r"提交|删除|刪除|购买|購買|支付|付款|下单|下單|发送|發送|确认|確認|预订|預訂|发布|發佈|注销|取消(?:订单|订阅|訂單)|"
             r"삭제|보내기|전송|구매(?! ?내역)|결제(?! ?내역)|주문(?! ?내역)|예약(?! ?내역)|탈퇴|해지")
IRREVERSIBLE = re.compile(rf"\b(?:{'|'.join(_WORDS)})\b|{_NO_EDGES}", re.I)
# A place to look at, not a deed: "Order history", "Book reviews", "Payment methods". Only where nothing else is said.
LOOKS_AT = re.compile(
    r"^(?:(?:view|see|show|open|track|my|your|all)\s+)?(?:orders?|book|post|payments?|transfer|bid|refund|register|reply)\s+"
    r"(?:history|status|details|overview|reviews?|guide|policy|methods?|options|list|summary|tracking|confirmation|number)$|"
    r"^(?:view|see|show|track)\s+(?:\w+\s+)?(?:orders?|bookings?|payments?|posts?|refunds?)$|^remove (?:all )?filters?$|"
    r"^pay as you go\b(?!.*\b(?:buy|order)\b)", re.I)

# Cookie and consent buttons: a replay skips one that does not show this time.
CONSENT = re.compile(
    r"\b(reject|decline|refuse|deny|necessary|essential|accept|agree|allow|consent|cookies?|got it|dismiss|close|"
    r"weigeren|afwijzen|akkoord|ablehnen|zustimmen|akzeptieren|refuser|accepter|rifiuta|accetta|rechazar|aceptar|"
    r"recusar|aceitar|odrzuć|akceptuj)\b", re.I)


class Quote(str):
    """Text from the page (an element's label, a sample of what changed) that a message quotes: in repr quotes, or as
    it is when `bare`."""

    def __new__(cls, text, bare=False):
        self = super().__new__(cls, text)
        self.bare = bare
        return self


class Said(str):
    """A message made of Jet's own words and Quotes from the page. As a str it reads as it always has; `parts` keeps
    the two apart, so a reply can mark the page's text as the page's (the MCP server fences it) and leave Jet's own
    words as they are."""

    def __new__(cls, *parts):
        self = super().__new__(cls, "".join(
            (str(p) if p.bare else repr(str(p))) if isinstance(p, Quote) else p for p in parts))
        self.parts = parts
        return self


def plain(result):
    """`result` (a run's or a replay's) with its messages as plain str: the detail, the stale retries and a repaired
    skill's reason. What the library hands out; only the MCP server asks for the Said parts (said=True)."""
    out = dict(result)
    if out.get("detail") is not None:
        out["detail"] = str(out["detail"])
    out["stale"] = [str(s) for s in out.get("stale") or []]
    if (out.get("skill") or {}).get("because") is not None:
        out["skill"] = {**out["skill"], "because": str(out["skill"]["because"])}
    return out


def norm(text):
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def shape(text):
    """The label with its numbers blanked out: '213 comments' and '87 comments' have the same shape."""
    return re.sub(r"\d+(?:[.,]\d+)*", "#", norm(text))


BIN = re.compile(r"\b(?:trash|(?:recycle |rubbish )?bin|garbage|deleted?|prullenbak|papierkorb|corbeille|papelera|cestino|lixeira)\b", re.I)


def irreversible(action):
    label = " ".join((action.get("label") or "").split())
    if action.get("drag"):  # dropped on a bin or a "Delete" area: what is dragged says nothing about that
        where = label.rsplit(" → ", 1)[-1]
        return bool(BIN.search(where) or IRREVERSIBLE.search(where))
    return action.get("kind") == "click" and bool(IRREVERSIBLE.search(label)) and not LOOKS_AT.search(label)


# Buttons that change something though it can be undone: no click to take on a guess.
CHANGES = re.compile(
    r"\b(save|submit|add|create|apply|update|upload|download|upvote|vote|like|follow|join|log ?(?:in|out)|sign ?(?:in|up|out)|"
    r"start|play|opslaan|toevoegen|aanmaken|toepassen|speichern|hinzufügen|erstellen|anwenden|enregistrer|ajouter|créer|"
    r"appliquer|guardar|añadir|crear|aplicar|salvar|adicionar|criar|salva|aggiungi|crea|applica)\b", re.I)


# What a button that only shows something is called. A button's name is all there is to go by when it is not a link, a tab
# or a menu: a square of a game board or "Pay" is an ordinary button too.
LOOKS = re.compile(
    r"\b(more|menu|show|view|see|open|details?|next|previous|prev|expand|options|actions|search|find|filter|sort|close|back|"
    r"all|info|help|read|browse|list|settings|toggle navigation|meer|menu|toon|bekijk|volgende|vorige|zoek\w*|mehr|anzeigen|"
    r"weiter|zurück|such\w*|voir|plus|suivant|retour|recherch\w*|ver|más|siguiente|buscar|mostra|avanti|mais|próxim[oa])\b|"
    r"^[^\w]*$|[▼▾▿⌄]", re.I)
# Links that do something when followed: the few names for it that sites use on a plain link.
LINK_ACTS = re.compile(r"^\W*(log ?out|sign ?out|log ?off|add to|remove|pause|resume|like|follow|unfollow|(?:up|down)?vote|buy|pay|"
                       r"order now|unsubscribe|subscribe|leave|quit|uitloggen|abmelden|déconnexion|cerrar sesión)\b", re.I)


# A check that the visitor is a person: by the words on it, or by whose frame it sits in.
HUMAN_CHECK = re.compile(
    r"(?:not|n[o']t|no soy|geen|kein|pas|non sono|n[aã]o sou|inte|ikke|nie jestem)\s+(?:an?\s+|een\s+|un\s+|um\s+|en\s+)?"
    r"(?:robot|rob[oô]|roboter|robotem)\b|\b(?:verify|confirm|prove)\s+(?:that\s+)?you(?:'re| are)\s+(?:a\s+)?human|"
    r"\bi(?:'m| am)\s+(?:a\s+)?human\b|captcha\b", re.I)
CHECK_HOSTS = re.compile(r"(?:^|\.)(?:recaptcha\.net|hcaptcha\.com|challenges\.cloudflare\.com|arkoselabs\.com|funcaptcha\.com|"
                         r"geetest\.com|captcha-delivery\.com|bottyfier\.com)(?:/|$)|(?:^|\.)google\.com/recaptcha/", re.I)


def human_check(action):
    """A control that checks the visitor is a person ("I'm not a robot"), known by its words or by the frame it is in
    (`frame_url`, set by the browser layer). Jet does not tick these: that is for a person."""
    if action.get("kind") != "click":
        return False
    url = urlsplit(action.get("frame_url") or "")
    return bool(HUMAN_CHECK.search(action.get("label") or "")
                or url.hostname and CHECK_HOSTS.search(url.hostname + url.path))


def only_looks(action):
    """A click that can be tried on a guess: it opens or shows something (a link, a menu, a tab, a pager). Not one that
    sends a form, ticks a choice or saves a file (`deed`, from the snapshot), nor a button named for a change."""
    label = " ".join((action.get("label") or "").split())
    if action.get("deed") or action.get("drag") or action.get("gesture") or irreversible(action):
        return False
    if action.get("jump") or action.get("to_end"):
        return True
    if action.get("role") == "link":
        return not LINK_ACTS.search(label.split(" › ")[-1])
    if CHANGES.search(label):
        return False
    return action.get("role") != "button" or "expanded" in action or bool(LOOKS.search(label))


SAVE = re.compile(r"\W*(?:save|apply|update|opslaan|bewaren|toepassen|speichern|übernehmen|enregistrer|appliquer|guardar|"
                  r"aplicar|salvar|salva)(?: (?!as\b|for\b|to\b)\w+){0,3}\W*", re.I)
NOT_SAVE = re.compile(r"\b(?:don'?t|do not|not|without|never|niet|zonder|nicht|ohne|sans|sin)\b[^.]{0,30}\b(?:sav|submit|send|appl|opslaan|speicher)|"
                      r"\b(?:sav|submit|send|appl|sla|opslaan|speicher)[^.]{0,30}\b(?:my ?self|our ?selves|zelf|selbst|selber)\b|"
                      r"\b(?:my ?self|zelf|selbst|selber)\b[^.]{0,30}\b(?:sav|submit|send|appl|opslaan|speicher)", re.I)


def unsaved(goal, state, history):
    """The button that saves, where the last step put a tick on or off and nothing has saved it, or None. Settings with
    a Save button under them are not set until it is pressed, also when the goal does not say so."""
    last = history[-1] if history else None
    asked = bool(re.search(r"\b(?:sav(?:e|ing)|opslaan|sla\b.*\bop|speicher)", goal or "", re.I))
    if not last or last.get("was") is None and not (asked and last.get("kind") in ("fill", "select")) or NOT_SAVE.search(goal or ""):
        return None
    found = [a for a in state["actions"] if a.get("kind") == "click" and a.get("role") == "button" and SAVE.fullmatch(a["label"])
             and not irreversible(a)]
    return found[0] if len(found) == 1 else None


CALCULATE = re.compile(r"\W*(?:re)?(?:calculate|compute|bereken(?:en)?|berechnen|calculer|calcular|calcola)(?: (?!as\b|for\b)[\w']+){0,3}\W*", re.I)


def uncalculated(state, history):
    """The button that works out the answer, where a value was changed on this page after it was last pressed, or None.
    Until then the page shows the outcome of the old values (2027-01-02, a mortgage: 5% typed, the amount for 7.483%)."""
    found = [a for a in state["actions"] if a.get("kind") == "click" and a.get("role") == "button" and CALCULATE.fullmatch(a["label"])
             and not irreversible(a)]
    if len(found) != 1:
        return None
    for h in reversed(history):
        if h.get("url", "").split("#")[0] != state["url"].split("#")[0] or h.get("action") == found[0]["label"]:
            return None
        if h.get("kind") in ("fill", "select") or h.get("was") is not None or h.get("role") == "radio":
            return found[0]
    return None


def starts_over(action, state, history):
    """Typing in a field that was filled in before, on another page, with pages opened since: the whole way again. Nearly
    always the goal was reached and not noticed (2027-01-02, wikidata.org: the right page at step 14, then from the top)."""
    if action.get("kind") != "fill" or not history:
        return False
    first = next((i for i, h in enumerate(history) if h.get("kind") == "fill" and h.get("action") == action["label"]), None)
    return first is not None and sum(h.get("kind") == "click" and h.get("led_to", h.get("url")) != h.get("url") for h in history[first + 1:]) >= 2


def next_of(text, action, state, history):
    """The value for a field that got `text` before on this page to no avail: "Japan and Brazil" in a box that takes one
    name is typed one by one, the first part not typed yet. `text` itself where there is nothing to split."""
    here = [h.get("text") for h in history if h.get("kind") == "fill" and h.get("action") == action["label"]
            and h.get("url", "").split("#")[0] == state["url"].split("#")[0]]
    if text not in here or "{{" in text:
        return text
    parts = [p.strip() for p in re.split(r"\s*,\s*(?:and\s+|en\s+|und\s+|et\s+|y\s+)?|\s+(?:and|en|und|et|y|&)\s+", text) if p.strip()]
    return next((p for p in parts if p not in here), text) if len(parts) > 1 else text


SEARCH = re.compile(r"\W*(?:search|go|find|zoek(?:en)?|suchen?|rechercher|buscar|cerca)\W*", re.I)


def unsearched(goal, state, history):
    """The search button, where the last step typed in a field and nothing sent it: a search that was only typed has
    found nothing, so the goal is not reached yet (2027-01-02, a pet shop: "done" with one of two pets in the cart)."""
    last = history[-1] if history else None
    if not last or last.get("kind") != "fill" or re.search(r"\b(?:don'?t|do not|without|niet|zonder|nicht|ohne)\b[^.]{0,30}\b(?:search|send|submit|zoek|such)", goal or "", re.I):
        return None
    found = [a for a in state["actions"] if a.get("kind") == "click" and a.get("role") == "button" and SEARCH.fullmatch(a["label"])]
    return found[0] if len(found) == 1 else None


def typed_in_vain(history):
    """The last step typed what it had typed in that field on that page before. Once more will not help either
    (2027-01-02, a calculator site: the same search twelve times). A list that each Enter adds to gets one more try, and
    a click in between is a reason to type it again: it closed the list of cities before one was picked."""
    last = history[-1] if history else {}
    if last.get("kind") != "fill":
        return False
    since = max((i for i, h in enumerate(history) if h.get("kind") in ("click", "select", "back")), default=-1)
    return sum(all(h.get(k) == last.get(k) for k in ("kind", "action", "text", "url")) for h in history[since + 1:]) >= (
        3 if last.get("adds") else 2)


def without_unit(text, action, state):
    """"180 cm" for a field with its own "cm" printed after its name is typed as 180: such a field takes a number, and
    shows no outcome for anything else (2027-01-02, a BMI calculator)."""
    number = re.fullmatch(r"([\d.,]+)\s*([^\W\d_]{1,4}|[%€$£])", (text or "").strip())
    lines = [line.strip() for line in (state.get("text") or "").split("\n")]
    if not number or action["label"].strip() not in lines:
        return text
    at = lines.index(action["label"].strip())
    return number[1] if number[2] in lines[at + 1:at + 3] else text


def unlisted(state, history):
    """(field, word) to type again where a list filtered by a plural shows nothing like it ("euros" on a currency list
    that has "Euro"), or None."""
    last = history[-1] if history else None
    typed = (last.get("text") or "").strip() if last else ""
    if not last or last.get("kind") != "fill" or not re.search(r"[^\W\d_]{3}s$", typed) or typed.lower().endswith("ss") or "{{" in typed:
        return None
    offered = [a["label"].casefold() for a in state["actions"] if a.get("kind") == "click" and (
        a.get("role") == "option" or a["label"].startswith(last["action"] + " › "))]
    field = next((a for a in state["actions"] if a.get("kind") == "fill" and a["label"] == last["action"]), None)
    if not offered or not field or any(typed.casefold() in o for o in offered):
        return None
    return field, typed[:-1]


def _same_word(a, b):
    return a == b or a.rstrip("s").rstrip("'’") == b.rstrip("s").rstrip("'’")


def lookalike(item, names):
    """`item` (the text of a row) has a name that is nearly one of `names`, and none of them itself: "Karin Bosch" or
    "Karim Bos" for "Karin Bos", #1044 for #1043."""
    words = re.findall(r"#?[\w'’.-]*\w", (item or "").casefold())
    near = False
    for name in names:
        want = re.findall(r"#?[\w'’.-]*\w", name.casefold())
        for i in range(len(words) - len(want) + 1 if want else 0):
            pairs = list(zip(want, words[i:i + len(want)], strict=True))
            if all(_same_word(a, b) for a, b in pairs):
                return False
            near = near or all(_same_word(a, b) or SequenceMatcher(None, a, b).ratio() >= 0.7 for a, b in pairs)
    return near


_UNITS = {w: n for n, ws in enumerate((
    "zero nul null zéro cero", "one een één eins eine einen ein un une uno una", "two twee zwei deux dos",
    "three drie drei trois tres", "four vier quatre cuatro", "five vijf fünf cinq cinco", "six zes sechs seis",
    "seven zeven sieben sept siete", "eight acht huit ocho", "nine negen neun neuf nueve", "ten tien zehn dix diez",
    "eleven elf onze", "twelve twaalf zwölf douze doce", "thirteen dertien dreizehn treize trece",
    "fourteen veertien vierzehn quatorze catorce", "fifteen vijftien fünfzehn quinze quince", "sixteen zestien sechzehn seize",
    "seventeen zeventien siebzehn", "eighteen achttien achtzehn", "nineteen negentien neunzehn",
    "twenty twintig zwanzig vingt veinte")) for w in ws.split()}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_SOME = (("half a dozen", 6), ("dozen", 12), ("dozijn", 12), ("dutzend", 12), ("couple", 2), ("pair", 2))


def as_number(text):
    """What to type into a number field for "two", "a couple" or "35 degrees": the browser takes only digits there, and
    "two" left it empty (2027-01-01: 0 mugs in the cart, 17 of 30). Unchanged where it holds no number, or several."""
    if not text or "{{" in text or re.fullmatch(r"\s*[-+]?\d+(?:[.,]\d+)?\s*", text):
        return text
    digits = re.findall(r"(?<![\w.,])[-+]?\d+(?:[.,]\d+)?(?![\d])", re.sub(r"[€$£]", " ", text))
    if digits:
        return digits[0] if len(digits) == 1 else text
    low = text.lower()
    for word, n in _SOME:
        if re.search(rf"\b{word}\b", low):
            return str(n)
    found, words = [], re.findall(r"[^\W\d_]+", low)
    for i, w in enumerate(words):
        if w in _TENS:
            unit = _UNITS.get(words[i + 1], 0) if i + 1 < len(words) else 0
            found.append(_TENS[w] + (unit if 0 < unit < 10 else 0))
        elif w in _UNITS and not (i and words[i - 1] in _TENS and _UNITS[w] < 10):
            found.append(_UNITS[w])
    return str(found[0]) if len(found) == 1 else text


TURNS_PAGE = re.compile(
    r"[^\w]*(?:(?:go to |the )?(?:next|previous|prev|first|last|older|newer)(?: page| posts| results| entries)?|(?:page )?\d{1,3}|"
    r"volgende|vorige|nächste|weiter|zurück|vorherige|suivante?|précédente?|siguiente|anterior|próxim[oa]|successiv[oa]|"
    r"precedente)(?: pagina| seite| página)?[^\w]*|[«»‹›<>←→]+", re.I)


def turns_page(action):
    """A link to another page of the same list: a page number, Next, an arrow. Not "Next steps" or "Last Christmas"."""
    label = " ".join((action.get("label") or "").split())
    return label.startswith("Pages › ") or bool(TURNS_PAGE.fullmatch(label.split(" › ")[-1]))


GENERAL = set("""open opens show find look page pages about with that this from where what which have into their there the and
 for van het een met over naar open documentation docs reference guide manual website site section information list view
 read more learn goal chapter article""".split())


def _stems(text):
    words = re.findall(r"[^\W_]{3,}", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text).lower()) + re.findall(r"[^\W_]{3,}", text.lower())
    return {re.sub(r"(?:ies|es|s|y|e)$", "", w) if len(w) > 4 else w for w in words if w not in GENERAL}


def named_alike(goal, links, limit=6):
    """The links whose names share the goal's own words, closest first: each word shared counts, each other word takes off
    a little ("Generics" before "More on Functions: Generic Functions")."""
    wanted, rated = _stems(goal), []
    for link in links:
        words = _stems(link["label"])
        if shared := len(words & wanted):
            rated.append((shared - 0.25 * len(words - wanted), link))
    return [link for _, link in sorted(rated, key=lambda r: -r[0])[:limit]]


SEARCHLIKE = re.compile(r"\b(search|find|query|look ?up|filter|zoek\w*|such(?:e|en)|buscar|recherch\w*)\b", re.I)


def searchlike(step):
    """A field Enter submits: a search box, a combobox, or a one-line field named for searching. Not a form's address
    or message field, where Enter adds a line or does nothing."""
    return step.get("role") in ("searchbox", "combobox") or bool(step.get("searches")) or bool(SEARCHLIKE.search(step.get("action") or ""))


def needs_asking(action, history):
    """With `confirm`: a click that can't be taken back, or Enter, which sends whatever field was typed into (a chat
    message, a form). Enter in a search box only searches."""
    if action.get("kind") == "key" and action.get("key") == "Enter":
        return not (history and history[-1].get("kind") == "fill" and searchlike(history[-1]))
    return irreversible(action)


# A name that says "go on" and not what happens then.
GOES_ON = re.compile(r"^\W*(?:proceed|continue|ok(?:ay)?|yes|go ahead|next|complete|done|agree|accept|i agree|doorgaan|ga (?:door|verder)|"
                     r"verder|akkoord|ja|weiter|fortfahren|continuer|oui|continuar|sí|aceptar|continua|avanti|sì|dalej|fortsätt)\b", re.I)


def unclear(action):
    """With `confirm`: a click the word list lets through though its name does not say that it only shows something. What it
    does is asked of the model (model.risky). Ticks and choices are not: they can be put back."""
    if action.get("kind") != "click" or irreversible(action) or action.get("role") not in ("button", "link", "menuitem", None):
        return False
    label = " ".join((action.get("label") or "").split())
    return not only_looks(action) or bool(GOES_ON.search(label))


def pending_step(action, actions, history=()):
    """What is asked about: {kind, label, role}, and where the label does not say it all `item` (the text of the row
    the control is in; for Enter, the field and what was typed) and `nth` (its place among controls labelled alike)."""
    asked = {"kind": action["kind"], "label": action["label"], "role": action.get("role")}
    if action["kind"] == "key":
        if history and history[-1].get("kind") == "fill":
            asked["item"] = f"{history[-1].get('action')}: {history[-1].get('text')}"[:200]
        return asked
    if action.get("item"):
        asked["item"] = action["item"][:200]
    if nth := target_info(action, actions)["nth"]:
        asked["nth"] = nth
    return asked


def why_asked(asked):
    of = (" (", Quote(asked["item"][:120]), ")") if asked.get("item") else ()
    return Said("stopped before ", Quote(asked["label"][:80]), *of, ", which can't be taken back: confirm to go ahead")


def same_control(pending, actions):
    """The control `pending` (see pending_step) names, on a page looked at again (after a person confirmed it); None
    when it is gone. A person said yes to one item: a control alike in another row is not it."""
    hits = [a for a in actions if a.get("kind") == pending.get("kind") and pending.get("role") in (None, a.get("role"))
            and norm(a.get("label")) == norm(pending.get("label"))]
    if pending.get("item") and pending.get("kind") != "key":
        hits = [a for a in hits if norm((a.get("item") or "")[:200]) == norm(pending["item"])]
        return hits[0] if hits else None
    return hits[min(pending.get("nth", 0), len(hits) - 1)] if hits else None


STATES = ("expanded", "selected", "pressed", "checked")


def target_info(action, actions):
    """How to find this control again later: its place among controls with the same label (and with the same shape
    of label, for labels with numbers that change), plus what a replay needs to repeat it."""
    kind, role = action.get("kind"), action.get("role")
    same = [a for a in actions if a.get("kind") == kind and a.get("role") == role
            and norm(a.get("label")) == norm(action.get("label"))]
    alike = [a for a in actions if a.get("kind") == kind and a.get("role") == role
             and shape(a.get("label")) == shape(action.get("label"))]
    info = {"nth": next((i for i, a in enumerate(same) if a is action), 0),
            "nth_shape": next((i for i, a in enumerate(alike) if a is action), 0)}
    if kind == "click" and "node" in action:
        info["alike"] = len(same)
        if action.get("item") and (len(same) > 1 or irreversible(action)):
            info["item"] = action["item"]  # which of them: the text of its row
        for key in STATES:
            if key in action:
                info["was"] = {key: action[key]}  # on or off before the click, so a replay does not flip it back
    if kind == "key":
        info["key"] = action.get("key")
    if kind == "select":
        info["value"] = action.get("value")
    if kind == "scroll":
        info["delta"] = action.get("delta")
    if action.get("frame"):
        info["in_frame"] = True
    if action.get("menu") is not None or action.get("panel") is not None:
        info["in_menu"] = True  # in a closed menu or a scroll box: a replay asks for those to find it again
    return info


def named(rows):
    """Real results have names: at least 3 rows, most with a title or a price. Rows of bare links are a wrong list."""
    return len(rows) >= 3 and sum(1 for r in rows if r.get("title") or r.get("price")) >= 0.6 * len(rows)


def best_list(lists):
    """The page's results: the highest-scoring list whose rows have names (None when there is none)."""
    return next((lst for lst in lists or [] if named(lst.get("rows") or [])), None)


def end_lines(before, after, n=5):
    """Lines that appeared during the run (on the final screen, not the first): evidence a replay can look for.
    Short lines without numbers first, as those are least likely to change from one day to the next."""
    seen = set((before or "").split("\n"))
    new = [line.strip() for line in (after or "").split("\n")
           if line.strip() and line not in seen and 4 <= len(line.strip()) <= 120]
    new.sort(key=lambda line: (bool(re.search(r"\d", line)), len(line)))
    return list(dict.fromkeys(new))[:n]
