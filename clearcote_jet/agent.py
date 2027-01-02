"""The loop: observe → the decision model picks a step → (a value for TYPE_TEXT) → humanized act → repeat."""

import asyncio
import inspect
import re
import time
from collections import Counter
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError

from .browser import BrowserClosed, StalePage
from .describe import (Quote, Said, as_number, best_list, end_lines, human_check, irreversible, lookalike, named_alike, needs_asking, next_of,
                       only_looks, pending_step, plain, same_control, searchlike, starts_over, target_info, turns_page, typed_in_vain, unclear,
                       uncalculated, unlisted, unsaved, unsearched, why_asked, without_unit)
from .model import (KIND_MIN, asks_made_up, is_human_check, made_up_kind, MAX_RANKED_BLOCKS, MET_MIN, NEIGHBOUR_MIN, RISKY_MIN, UNFINISHED_MIN, NeedsInput, add_usage, answered, choose, estimate_usd, field_context, field_text, finished, goal_met,
                    page_view, quote_for, rank_blocks, second_look, resolve, resolve_redirects, risky, screen_anchor, split_chunks, twice, unfinished, weigh,
                    why_stopped)
from .questions import MAX_SCROLL_STREAK, MAX_STEPS, MENU_SCROLL_STREAK, NEXT_DOOR, OTHER_KIND, UNSENT
from .rank import opened, ranking, ranks_by, same_item, value
from .shortcut import find_shortcut
from .values import KINDS, MadeUp
from .slots import SECRETS, SLOT, MissingValue, Values, WrongSite, each_string, slots, token

TOP_BLOCKS = 8
# Before a run ends as blocked, the page gets this long to change (results loading, a control turning on).
ARRIVAL_WAIT_SECONDS = 3
BLOCKED_WAIT_SECONDS = 6
# After a click that may send a form (a button, or Enter) left the run on the same page, a BLOCKED there waits up to
# this long from that click for the page to move on. A sign-in posts, waits for the server and only then redirects:
# on www.clearcotelabs.com (2026-12-21) that took longer than BLOCKED_WAIT_SECONDS, the run ended blocked on the login
# page and the dashboard opened a few seconds later.
SUBMIT_WAIT_SECONDS = 30
# A BLOCKED becomes the model's best untried click when clicking had at least this much of its weight (P(CLICK) times
# the target's probability): a real candidate, not noise.
FALLBACK_MIN = 0.02
# A click the decision model is this unsure of (its target's probability) may be wandering on from a page that already
# answers the goal: the text model checks that page first. On 2026-12-15 every goal-named click came at 1.0 and every
# click that wandered off the right page ("Homepage" after "Learn more") at 0.02-0.36.
UNSURE_CLICK = 0.5
# A link passed over for another one, though it had at least this much of the clicks' weight, is worth going back for
# when the run gets stuck (2026-12-31, gutenberg.org: "Popular" 0.28-0.37 against "find more" 0.38-0.47, and only the
# first one leads to yesterday's list: 6 of 21 runs got there).
FORK_MIN = 0.15
DETOUR_MIN = 0.08  # a link passed over, good enough to try once from a page that was doubted and called done again
MAX_DETOUR = 12  # steps such a try may take
MAX_RETURNS = 2  # per run
MAX_DOUBTS = 2  # times per run a DONE is looked at again
MAX_WEIGHS = 3  # times per run the page a run wants to end on is weighed against the links it passed over
CONSENT = re.compile(r"cookie|consent|accept|agree|declin|refus|reject|dismiss|akkoord|weiger", re.I)
SURE_UNDO = 0.9  # a tick put on or off is only put back when the model is this sure it was wrong
MAX_ANSWER_CHECKS = 3  # per run, and at most once per page: each is one text-model request


def _hidden(action):
    """A control offered only when the run is stuck: a link in a closed menu, or one scrolled away in a scroll box."""
    return action.get("menu") is not None or action.get("panel") is not None or any(
        action.get(k) for k in ("jump", "card", "to_end", "drag", "gesture", "below"))


def way_not_taken(forks, history, least=FORK_MIN):
    """The best click passed over on an earlier page, to go back for, or None. `forks`: [{url, label, role, p, step}],
    `step` the number of steps done before that choice. Only where every step since then only looked around: going back
    after a form was filled in or something was changed could lose it, or do it twice."""
    tried = {(_page_of(h.get("url")), h.get("action")) for h in history}
    open_ = [f for f in forks if f["p"] >= least
             and (_page_of(f["url"]), f["label"]) not in tried and all(
        h["kind"] in ("scroll", "find", "wait", "back") or h.get("looked")
        for h in history[f["step"]:])]
    return max(open_, key=lambda f: f["p"], default=None)


def just_looked(history):
    return all(h["kind"] in ("scroll", "find", "wait", "back") or h.get("looked") for h in history)


def _same(url):
    return _page_of(url).rstrip("/")


def same_site(a, b):
    a, b = (re.sub(r"^www\.", "", (urlsplit(u).hostname or "")) for u in (a, b))
    return bool(a and b) and (a == b or a.endswith("." + b) or b.endswith("." + a))


def guesses(action, clicks):
    """A toss-up between like controls that do something ("middle right: empty", "bottom right: empty"): a wrong one can't
    be taken back (2027-01-01, tic-tac-toe: 0.31 to 0.26, a lost game). Not a cookie wall, where either choice clears it."""
    if len(clicks) < 2 or only_looks(action) or action.get("role") != "button" or CONSENT.search(action["label"]):
        return False
    other = next((a for a, _ in clicks if a is not action), None)
    p = {id(a): p for a, p in clicks}
    words = lambda a: set(re.findall(r"\w{3,}", a["label"].lower()))  # noqa: E731
    return bool(other and p.get(id(action), 1) < 0.4 and p[id(action)] - p[id(other)] < 0.15 and words(action) & words(other))


def enough(history, state):
    """How sure the goal check must be. Less where the run only looked around and a click it was sure of has just opened
    this page: nothing can be half done there (2027-01-01: the right invoice was open, and the check said 0.71)."""
    last = history[-1] if history else None
    sure = last and last["kind"] == "click" and last.get("probability", 0) >= 0.9 and _page_of(last["url"]) != _page_of(state["url"])
    return 0.6 if sure and all(h["kind"] in ("scroll", "find", "wait", "back") or h.get("looked") for h in history) else MET_MIN


def open_question(goal, state):
    """A question on screen that the goal has an answer for and that is still open: a radio button named like the goal,
    in view, with none chosen."""
    radios = [a for a in state["actions"] if a.get("kind") == "click" and a.get("role") == "radio" and not _hidden(a)]
    return bool(radios) and not any(str(a.get("checked")).lower() == "true" for a in radios) and bool(named_alike(goal, radios))


def back_and_forth(state, history):
    """The last steps only scrolled on this page, and turned round."""
    ways = []
    for h in reversed(history):
        if h["kind"] != "scroll" or _page_of(h["url"]) != _page_of(state["url"]):
            break
        ways.append(h["action"])
    return len(set(ways)) > 1


def undoes(action, state, history):
    """A click that puts back a checkbox or switch this run has just changed on this page (`was`: how it stood then)."""
    here = _page_of(state["url"])
    return action.get("checked") is not None and any(
        h.get("was") is not None and h["was"] != action["checked"] and h["action"] == action["label"]
        and h.get("item") == action.get("item") and _page_of(h["url"]) == here for h in history)


def someone_elses(action, state, names):
    """One of several buttons of the same name ("Open profile"), in a row that is none of what the goal calls by name:
    no guess is made on it (2027-01-01: "Karin Bosch" opened for "Karin Bos", 3 of 3)."""
    item = action.get("item")
    return bool(item and names and sum(a["label"] == action["label"] for a in state["actions"]) > 1
                and not any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", item, re.I) for n in names))


def without_spent_search(state, history):
    """`state` without the search box whose search led nowhere: the run went back after it, and would type the same
    words again (2026-12-31 python.org: its second chance went to the same empty results, 3 of 5)."""
    back = max((i for i, h in enumerate(history) if h["kind"] == "back"), default=0)
    spent = {h["action"] for h in history[:back] if h["kind"] == "fill" and h.get("looked")}
    actions = [a for a in state["actions"] if not (a.get("kind") == "fill" and a["label"] in spent)]
    return {**state, "actions": actions} if spent else state


def _with_named(state, goal):
    """`state` with the controls past the first 250 on screen that the goal speaks of: every word of theirs is in it."""
    rest = state.get("rest")
    if not rest:
        return state
    said = set(re.findall(r"\w+", goal.lower()))
    named = [a for a in rest if (w := re.findall(r"\w+", a["label"].lower())) and said.issuperset(w)][:30]
    actions = state["actions"]
    n = sum(1 for a in actions if "node" in a)
    actions = actions[:n - len(named)] + named + actions[n:] if named else actions
    return {**{k: v for k, v in state.items() if k != "rest"},
            "actions": [{**a, "id": f"e{i + 1}"} if "node" in a else a for i, a in enumerate(actions)]}


def goal_names(goal):
    """What a goal calls by name: quoted text, a run of capitalised words ("The Salt Road"), a code of three or more
    characters with a digit ("#1043"). Not years, and not a single capitalised word: both are found all over a site."""
    text = SLOT.sub(" ", goal or "")
    names = [m.group(1) for m in re.finditer(r"[\"“‘]([^\"“”‘’]{4,80})[\"”’]", text)]
    names += [m.group(1) for m in re.finditer(r"(?<!\w)'([^']{4,80})'(?!\w)", text)]
    cap = r"[^\W\d_a-zß-ÿ][\w'’.-]*[\w]"
    for m in re.finditer(rf"{cap}(?:\s+(?:(?:of|the|and|de|van|der|den|la|le|du|&)\s+)*{cap})+", text):
        name = m.group(0)
        if m.start() == 0 or text[:m.start()].rstrip()[-1:] in ".!?:":
            name = name.split(None, 1)[1]  # "Open The Salt Road": the first word of a sentence is not the name's
        if len(name.split()) > 1:
            names.append(name)
    names += [w for w in re.findall(r"#?\w*\d[\w-]*", text) if len(w) >= 3 and not re.fullmatch(r"(?:19|20)\d\d", w)]
    return list(dict.fromkeys(names))[:6]


async def _below(session, page, state, names):
    """The first of `names` that is on this page but not on this screen, or None."""
    shown = " ".join(state["text"].split()).lower()
    for name in names:
        if " ".join(name.split()).lower() not in shown and await session.has_text(page, name):
            return name
    return None


KEYS = {"enter": "Enter", "return": "Enter", "escape": "Escape", "esc": "Escape", "tab": "Tab",
        "backspace": "Backspace", "delete": "Delete", "space": " ", "spacebar": " ", "up arrow": "ArrowUp",
        "arrow up": "ArrowUp", "down arrow": "ArrowDown", "arrow down": "ArrowDown", "left arrow": "ArrowLeft",
        "arrow left": "ArrowLeft", "right arrow": "ArrowRight", "arrow right": "ArrowRight", "page down": "PageDown",
        "page up": "PageUp", "home": "Home", "end": "End"}


def goal_keys(goal):
    """Keys the goal asks to press ("press Escape in the field", "hit the Enter key"), as steps the model can choose.
    Only when the goal speaks of pressing or keys: "enter your name" names no key."""
    low = (goal or "").lower()
    out, seen = [], set()
    for word, key in KEYS.items():
        w = re.escape(word)
        if key not in seen and re.search(rf"\b(?:press|hit|tap)\s+(?:the\s+)?{w}\b|\b{w}\s+key\b", low):
            seen.add(key)
            name = "Space" if key == " " else key
            out.append({"id": f"key_{name.lower()}", "kind": "key", "key": key,
                        "label": f"Press the {name} key (in the field or page that has focus)"})
    return out


NUMBERS = {"once": 1, "twice": 2, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10}


def goal_times(goal):
    """How many times the goal asks for a step: "three times", "5 times", "twice"; None when it does not say."""
    m = re.search(r"\b(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)\s+times\b|\b(twice)\b", goal or "", re.I)
    if not m:
        return None
    word = (m.group(1) or m.group(2)).lower()
    return int(word) if word.isdigit() else NUMBERS[word]


STEPPER = re.compile(r"\b(more|less|fewer|plus|minus|add|increase|decrease|increment|decrement|raise|lower|up|down|meer|minder|"
                     r"mehr|weniger|más|menos|augmenter|diminuer)\b|^\W*[+\-−–]\W*$", re.I)
_WORDS = re.compile(r"\S+")


def stepper(label):
    """A button to press more than once: "+", "Add guest", "More". Not "Add to cart" (pressed twice, 2027-01-02)."""
    return bool(STEPPER.search(label)) and len(label.split()) < 3


def _counted(before, after, action):
    """A click on a + or - button that moved one number on the page by one: (its label, the number now), or None."""
    a, b = _WORDS.findall(before), _WORDS.findall(after)
    if action.get("kind") != "click" or not STEPPER.search(action["label"]) or len(a) != len(b):
        return None
    moved = [(x, y) for x, y in zip(a, b) if x != y]
    if len(moved) != 1 or not all(n.isdigit() and len(n) < 4 for n in moved[0]) or abs(int(moved[0][1]) - int(moved[0][0])) != 1:
        return None
    return action["label"], int(moved[0][0]), int(moved[0][1])


def _short_of_number(goal, counter, history, state):
    """The + or - button again, when the number it moves is not yet the one number in the goal. The decision model
    stops one press early and saves (2026-12-31: 5 guests for 6, 2 of 2)."""
    numbers = {int(n) for n in re.findall(r"(?<![\w.,#-])\d{1,2}(?![\w-]|[.,]\d)", goal or "")}
    if not counter or not history or history[-1]["action"] != counter[0] or len(numbers) != 1:
        return None
    label, was, now = counter
    want = numbers.pop()
    if want == now or abs(want - now) >= abs(want - was):  # reached, or moving away from it
        return None
    return next((a for a in state["actions"] if a["kind"] == "click" and a["label"] == label), None)


def _short_of_count(goal, history, state):
    """The step to do again when the goal asks for the last click N times ("click Add Element exactly three times":
    the count right after that control's name), it was done fewer than N times in a row, it is still offered and it
    is not irreversible; else None."""
    if not history or history[-1]["kind"] != "click":
        return None
    label = history[-1]["action"]
    near = re.search(re.escape(label) + r"[^.,;]{0,25}?\b((?:\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)\s+times"
                     r"|twice)\b", goal or "", re.I)
    times = near and goal_times(near.group(1))
    if not times:
        return None
    done = 0
    for h in reversed(history):
        if h["kind"] != "click" or h["action"] != label:
            break
        done += 1
    if done >= times:
        return None
    return next((a for a in state["actions"] if a.get("kind") == "click" and a.get("label") == label
                 and not irreversible(a)), None)


def _typed_suggestion(step, state):
    """The suggestion offered for the field just typed into whose text is exactly what was typed ("From › Amsterdam
    Centraal" after typing "Amsterdam Centraal" into From), else None."""
    typed = (step.get("text") or "").strip().lower()
    if not typed:
        return None
    want = f"{step['action']} › {typed}".lower()
    return next((a for a in state["actions"] if a.get("kind") == "click" and a.get("label", "").lower() == want), None)


def _feed_grows(history, state):
    """Scroll down again rather than stop: the last scroll made the page taller (more loaded), the page goes on below,
    and fewer than MAX_SCROLL_STREAK scrolls were made in a row. The Scroll down action, or None."""
    if not history or history[-1]["kind"] != "scroll" or not history[-1].get("grew"):
        return None
    streak = 0
    for h in reversed(history):
        if h["kind"] != "scroll":
            break
        streak += 1
    if streak >= MAX_SCROLL_STREAK - 1:
        return None
    return next((a for a in state["actions"] if a.get("id") == "scroll_down"), None)


def _submits(action):
    """A step that may send a form and wait for the server: a click on a button (not a page dialog's), or Enter."""
    if action.get("dialog"):
        return False
    return (action.get("kind") == "click" and action.get("role") == "button") or \
        (action.get("kind") == "key" and action.get("key") == "Enter")


def _tried_here(action, state, history):
    """This control was already used on this page (same label, same URL)."""
    here = state["url"]
    return any(h.get("action") == action.get("label") and h.get("url") == here for h in history)


def _useless_key(action, state):
    """A control that changed nothing: this control (its node) on this page."""
    return action.get("kind"), action.get("label"), action.get("node"), _page_of(state["url"])


def _is_useless(action, state, useless):
    return _useless_key(action, state) in useless


def _page_of(url):
    """A page, for the menus rule: its URL without the #fragment (a jump within the page is the same page)."""
    return (url or "").split("#", 1)[0]


def anchored(goal, start_url, url):
    """The goal as the decision model sees it on `url`. A goal is written about the page the run starts on: once the run
    has left that page, "the link on this page" read on the new page sends it clicking on and on (2026-12-15: "click
    the link on this page and tell me the title" walked example.com → iana.org → About → Homepage → About until its
    budget). Away from the start page the goal says which page "this page" is."""
    if not start_url or _page_of(url) == _page_of(start_url):
        return goal
    return (f"{goal}\n(This goal was written on the start page {start_url}: \"this page\", \"here\" and the like in it "
            "mean that page, not the page shown now.)")


def something_entered(history):
    """A value was typed or chosen, or a tick put on or off, and nothing was pressed after it."""
    for h in reversed(history):
        if h["kind"] in ("fill", "select") or h.get("was") is not None:
            return True
        if h["kind"] in ("click", "key", "back"):
            return False
    return False


def _said(text, history):
    """A page's text without the lines that only show what was typed or chosen."""
    typed = {(h.get("text") or h["action"].split(" → ")[-1]).strip().casefold() for h in history if h["kind"] in ("fill", "select")}
    return [line for line in (" ".join(x.split()) for x in text.splitlines()) if line and line.casefold() not in typed]


def pressed_already(action, state, history):
    """This control was pressed on this page, and nothing was entered since: pressing it once more would do it twice."""
    for h in reversed(history):
        if _page_of(h["url"]) != _page_of(state["url"]) or h["kind"] in ("fill", "select") or h.get("was") is not None:
            return False
        if h["kind"] == "click" and h["action"] == action.get("label"):
            return not only_looks(action) and not STEPPER.search(action["label"])
    return False


async def typed_where(session, page, action, fill, text):
    """What to hand to Session.act for `text`: its {{slots}} filled in, and for a secret that is kept for one website, where
    it may go. WrongSite when the page or the field's frame is on another one."""
    sites = fill.sites(text)
    if sites is None:
        return fill.fill(text), {}
    return fill.fill(text, await session.origins(page, action)), {"only_on": sites}


async def _check_answered(goal, start_url, shown, history):
    """model.answered, where a failed request is no answer (the check is a bonus: the run goes on as it would)."""
    try:
        return await answered(goal, start_url, shown, history)
    except Exception:  # noqa: BLE001
        return None, None


async def _shown(session, page, state):
    """The page as the answer check reads it: its URL, title and the markdown around the current screen."""
    chunks = split_chunks(await session.settled_markdown(page))
    start = screen_anchor(chunks, state["text"])
    window = chunks[start:start + MAX_RANKED_BLOCKS]
    return {"url": state["url"], "title": state.get("title") or "", "text": "\n\n".join(window) or state["text"]}


def _retraces(action, state, history):
    """A click taken from this page before that led to another page, and the run is back here: taking it again walks
    a circle (the rules forbid following a path twice; the model did anyway, 2026-12-15)."""
    if action.get("kind") != "click":
        return False
    here = _page_of(state["url"])
    return any(h.get("kind") == "click" and h.get("action") == action.get("label") and _page_of(h.get("url")) == here
               and _page_of(h.get("led_to")) not in ("", here) for h in history)


def stopped(page, status, detail, title="", trace=None, elapsed=0):
    """The result of a task that ended before it began (or was stopped from outside): no answer read."""
    return {"status": status, "detail": detail, "url": page.url, "title": title, "elapsed_ms": elapsed,
            "actions": len(trace or []), "decisions": 0, "text_calls": 0,
            "timing": {"decide_ms": 0, "value_ms": 0, "browser_ms": elapsed},
            "usage": {"input_tokens": 0, "output_tokens": 0, "requests": 0, "estimated_usd": 0.0,
                      "text_model": {"input_tokens": 0, "output_tokens": 0, "requests": 0}},
            "stale": [], "trace": list(trace or []), "markdown": "", "block_scores": [], "items": []}


def needs_values(page, names):
    """A template run missing values for `names`: nothing is done."""
    return stopped(page, "needs_input", "No value given for " + ", ".join(token(n) for n in names))


async def ask(approve, pending, detail):
    """The caller's answer about a click that can't be taken back: True goes ahead."""
    answer = approve(pending, str(detail))
    return bool(await answer if inspect.isawaitable(answer) else answer)


async def run(session, goal, url=None, page=None, on_step=None, history=None, confirm=False, learn=False,
              said=False, values=None, secret=(), approve=None, max_steps=None, live=None, only_on=None):
    """Run one goal in a tab. Returns a result dict; the tab is left open for the caller to close.

    history: steps already done in this tab (a replayed skill that lost its way), so the loop carries on from them.
    confirm: stop before a click that can't be taken back (send, buy, book, delete...), and before Enter anywhere but
        in a search box, with status needs_confirmation and the step in `pending` (`item` in it: the row the control
        belongs to, or for Enter the field and its text); nothing is done.
    approve: with confirm, ask instead of stopping: approve(pending, detail) (it may be async) is called before such
        a click. True clicks it and the run goes on (the next such click is asked about again); False ends the run
        with status cancelled.
    learn: also note what a skill needs: how the run ended, how the results list is read, and the JSON request
        behind the list if there is one (result["learned"]).
    values, secret: `goal` is a template with {{slots}} (see slots.py). The model gets it with the plain slots
        filled in and the `secret` ones left as tokens; a token it types is typed as its value. A slot with no value
        ends the run at once with status needs_input. values=None: the goal is taken as it is written.
    max_steps: at most this many actions (default questions.MAX_STEPS).
    live: {slot: 2FA secret} (totp.py): that slot types the code of the moment it is typed, and is secret.
    only_on: {slot: [origin, ...]}: a secret slot that is typed on these websites only; on another the run ends blocked
        with reason wrong_site.
    result["reason"] says why a run did not simply finish: needs_login, bot_check, page_error, wrong_site or no_way_on with
        blocked and budget; unsure with a done that a second look doubted. result["quote"]: the line of the page that
        answers the goal ({text, url, probability}), copied from it; None when the goal asks for no information.
    A finished run carries `items`: the rows of the page's list of results, read without a model (empty if none).
    """
    page = page or await session.new_tab(url)
    fill = Values(values, secret, live, only_on)
    templated = values is not None
    if templated:
        if missing := fill.missing(slots(goal)):
            return needs_values(page, missing)
        goal = fill.for_model(goal)
    secrets = fill.secrets() if templated else ()
    hidden = SECRETS.set((*secrets, *SECRETS.get()))  # model.post_json takes these out of every request
    try:
        result = await _run(session, goal, page, on_step, history, confirm, learn, approve, max_steps or MAX_STEPS,
                            fill if templated else None)
    finally:
        SECRETS.reset(hidden)
    if secrets:  # whatever the page showed of a secret stays out of the result
        result = each_string(result, fill.mask)
    return result if said else plain(result)  # said: the messages as describe.Said, for the MCP server


async def _run(session, goal, page, on_step, history, confirm, learn, approve, max_steps, fill):
    started = time.perf_counter()
    ms = lambda: round((time.perf_counter() - started) * 1000)  # noqa: E731
    timing = {"decide_ms": 0, "value_ms": 0}
    # What this run costs: the decision model bills input tokens; a text model, if used, bills separately.
    decide_usage = {"input_tokens": 0, "output_tokens": 0, "requests": 0}
    text_usage = {"input_tokens": 0, "output_tokens": 0, "requests": 0}
    history, decisions, text_calls, pending_text, stale = list(history or []), 0, 0, None, []
    status, detail, verdict, window, scores = "blocked", None, None, [], []
    items, learned, pending, approved = [], None, None, None
    capture = session.capture_json(page) if learn else None
    reason = quote = None  # why it stopped (model.STOPPED and others), for the caller; the line of the page that answers
    asked_finished = set()  # steps done when a stuck end was asked about
    pressed_twice = {}  # (steps done, button): would pressing it once more do the same thing twice?
    before_entry, doubted_at = None, -1  # the page's text before the last values were entered; steps done at the last doubt
    finish_checked, risks = set(), {}  # pages where DONE was checked for a press left out; (page, label, row) -> may be final
    # Pages where the links inside closed menus (and the controls scrolled away inside a scroll box of their own) are
    # offered too, because the run got stuck there: the model chose BLOCKED, or scrolled MENU_SCROLL_STREAK times in a
    # row. Elsewhere they stay out, as every offered link costs tokens in every decision.
    menus_on = set()
    # Page states the run already waited on before taking BLOCKED: a page still loading (a spinner, a control about to
    # turn on) looks stuck for a few seconds; one wait per state tells that apart from a real dead end.
    # Pages (not page states: a clock or a carousel changes those every second) where a BLOCKED already waited, or
    # was already decided again without its useless steps.
    waited_on = set()
    retried_on = set()
    fell_back = set()  # pages where a BLOCKED was already turned into the model's best untried click
    submitted = None  # (page, ms) of the last step that may have sent a form and left the run on that page
    picked_suggestions = set()  # suggestions chosen because they match what was typed (once each)
    checked_on = set()  # pages the answer check already looked at (before an unsure click)
    # (kind, label, text) of an action that changed nothing, with the URL it was tried on: not done again there.
    useless = set()

    keys = goal_keys(goal)
    ranks = bool(ranks_by(goal)) and hasattr(session, "rows")  # "the cheapest": lists are sorted for the model
    named = goal_names(goal)
    names = named if hasattr(session, "has_text") else []
    dead_scroll = None  # (page state, id) of a scroll that moved nothing
    typed_on = set()  # pages where a click in a search box was turned into typing
    look_said = {}  # what the second look at the page a done run ended on said
    doubts = {}  # page -> what a second look at it said, where DONE was not believed
    no_value = {}  # page -> a field on it the goal has no value for
    kept = set()  # (page, label) of ticks left as this run put them
    invent, made = None, MadeUp()  # whether the goal asks for made-up values (asked at the first field); the ones made
    asked_human = set()  # (page, label) of tick boxes already asked about: a check that the visitor is a person?
    counter = None  # the number the last click on a + or - button moved: see _counted
    asked_met = set()  # page states where a BLOCKED was already asked whether the goal is reached
    sought = {}  # name -> how many pages it was looked up on, further down, before turning to the next page
    picked = {}  # page of an item -> (the list it was opened from, its name there)
    seen, returned = {}, set()  # page -> (title, value) of what was opened to compare; pages gone back to for it
    passed, weighed, weighs, settled = {}, set(), 0, None  # links named like the goal; pages weighed; the first page it would end on
    passed_by, gone_back = {}, set()  # page -> how far down an open question was; pages where the run went back to it
    singular = set()  # (page, word) typed again without its plural s
    scrolled_on = set()  # page states where scrolling stayed on offer, though a question was open
    unreachable = set()  # (page, label) of controls that could not be pressed, time after time
    detour = None  # steps done when a doubted page was left to try another link
    forks, went_back, forced = [], 0, None  # links passed over; times gone back for one; the one to take now
    redrawn = {}  # (page, label) -> times a click came too late because the page had replaced the control
    ranked = None  # (page, line, first names) of the last list that could be sorted; kept on the pages opened from it

    async def look(after=None):
        nonlocal ranked
        if _page_of(page.url) in menus_on:
            state = await session.observe(page, after=after, menus=True)
        else:
            state = await session.observe(page, after=after)
        state = without_spent_search(_with_named(state, goal), history)
        same = Counter(a["label"] for a in state["actions"] if a.get("role") == "button")
        void = no_value.get(_page_of(state["url"]))
        near = {a["label"] for a in state["actions"] if named and a.get("role") == "button" and same[a["label"]] > 1
                and lookalike(a.get("item"), named)}
        state = {**state, "actions": [a for a in state["actions"] if not (
            # The buttons of a list that has a name like the one asked for, but not that one (2027-01-01: "Karin Bosch"
            # for "Karin Bos", rated 0.95; without her, "Jan de Wit"), a field left empty for want of a value, a scroll that goes nowhere.
            a["label"] in near and someone_elses(a, state, named)
            or void and a.get("kind") == "fill" and a["label"] == void
            or dead_scroll and a.get("kind") == "scroll" and dead_scroll == (state["marker"], a.get("id")))]}
        if ranks:
            here = _page_of(state["url"])
            step = history[-1] if history else None
            if (ranked and here != ranked[0] and step and step["kind"] == "click" and _page_of(step["url"]) == ranked[0]
                    and (item := same_item(step["action"], ranked[2]))):
                picked[here] = (ranked, item)
            if here in picked:
                # An item opened from the list: a shop shows other lists on it ("recently viewed", without this item),
                # which made the right one look wrong (2026-12-31: the cheapest travel book, 7 of 7).
                ranked, item = picked[here]
                fact = f"This page is {item!r}, opened from the list on {ranked[0]}: {ranked[1]}"
            else:
                if found := ranking(goal, await session.rows(page)):
                    ranked = (here, *found)
                fact = ranked and ("The whole list on this page, on screen or not: " if here == ranked[0]
                                   else f"The list seen on {ranked[0]}: ") + ranked[1]
            if not ranked and step and here != _page_of(step["url"]) and hasattr(session, "main_price"):
                # No list with the values in it: they are on the pages themselves, seen one at a time.
                kind = ranks_by(goal)[0]
                if v := value(kind, await session.main_price(page) if kind == "price" else state["text"]):
                    seen[here] = (state.get("title") or here, v)
            if not fact and (best := opened(goal, seen)):
                fact = f"{len(seen)} pages opened so far, {best[0]}"
            elif not fact and seen:
                fact = "1 page opened so far: " + "; ".join(f"{n} ({v[1]})" for n, v in seen.values())
            if fact:
                state = {**state, "ranking": fact}
        if unreachable:
            state = {**state, "actions": [a for a in state["actions"] if (_page_of(state["url"]), a["label"]) not in unreachable]}
        if doubt := doubts.get(_page_of(state["url"])):
            state = {**state, "doubt": doubt}
        extra = list(keys)
        last = history[-1] if history else None
        # Any field takes Enter where the run is stuck: a name typed in place has no button to save it.
        if last and last["kind"] == "fill" and (searchlike(last) or last.get("adds") or _page_of(state["url"]) in menus_on) and not any(k["key"] == "Enter" for k in keys):
            label = last["action"]
            extra.append({"id": "key_enter", "kind": "key", "key": "Enter",
                          "label": f"Press Enter in {label!r} " + ("(submits it, as a search box's Search button does)"
                                                                  if searchlike(last) else "(adds or saves what was just typed there)")})
        if last and last["kind"] == "click" and (last.get("target") or {}).get("was", {}).get("expanded") == "false":
            # The menu this run has just opened: another click closes it (2027-01-01, journals.plos.org: 13 times).
            state = {**state, "actions": [a for a in state["actions"] if not (
                a.get("kind") == "click" and a["label"] == last["action"] and str(a.get("expanded")).lower() == "true")]}
        return {**state, "actions": state["actions"] + extra} if extra else state

    async def note_links():
        """Keep the links of this page that are named like the goal: one of them may turn out to be the better page."""
        if not hasattr(session, "links") or not just_looked(history):
            return
        try:
            found = await session.links(page)
        except PlaywrightError:
            return
        for link in named_alike(goal, [k for k in found if same_site(k["url"], state["url"]) and not turns_page(k)]):
            passed.setdefault(_same(link["url"]), {**link, "on": state.get("title") or state["url"]})

    async def open_address(action):
        """A link in a menu that does not open: go to its address, as the click would. Only where there is just one."""
        nonlocal learn
        if action.get("role") != "link" or action.get("frame") or not hasattr(session, "links") or not only_looks(action):
            return False
        name = action["label"].split(" › ")[-1]
        try:
            to = {k["url"] for k in await session.links(page) if k["label"] == name and same_site(k["url"], state["url"])}
            if len(to) != 1:
                return False
            await session.goto(page, to.pop())
        except PlaywrightError:
            if session.is_gone(page):
                raise
            return False
        learn = False
        return True

    async def nearer():
        """About to end here: is a link passed over more exactly what the goal asks for? Then open that one. Only where the
        run just looked around; where it ends stuck after this, it goes back to the page it had."""
        nonlocal state, verdict, learn, settled, weighs, status, detail
        here, last = _page_of(state["url"]), history[-1] if history else None
        if (weighs >= MAX_WEIGHS or here in weighed or not last or not hasattr(session, "links") or not just_looked(history)
                or not any(h["kind"] in ("click", "back") and h.get("led_to") and _page_of(h["led_to"]) == here != _page_of(h["url"])
                           for h in history)):
            return False
        weighed.add(here)
        await note_links()
        been = {_same(u) for h in history for u in (h.get("url"), h.get("led_to")) if u}
        others = [o for at, o in passed.items() if at != _same(here) and at not in been]
        others = named_alike(goal, others, 8)
        if settled and _page_of(settled["url"]) != here:
            others.append({**settled, "opened": True})
        if not others:
            return False
        weighs += 1
        try:
            best, p, used, took = await weigh(goal, state, others)
        except Exception:  # noqa: BLE001  a bonus: without an answer the run ends here as it would
            return False
        add_usage(decide_usage, used)
        timing["decide_ms"] += took
        if best is None:
            return False
        if not settled:
            settled = {"url": state["url"], "label": state.get("title") or state["url"], "on": last["url"]}
        return await open_instead(others[best], p)

    async def open_instead(other, p=1.0):
        nonlocal state, verdict, learn
        here = state["url"]
        try:
            await session.goto(page, other["url"])
        except PlaywrightError:
            if session.is_gone(page):
                raise
            return False
        history.append({"step": len(history) + 1, "action": f"Open {other['label'][:80]!r} instead", "kind": "back",
                        "role": None, "text": None, "text_source": None, "probability": round(p, 3), "alternatives": [],
                        "confidence": None, "decide_ms": 0, "at_ms": ms(), "url": here, "target": None,
                        "page_changed": True, "led_to": page.url})
        if on_step and inspect.isawaitable(reported := on_step(each_string(history[-1], fill.mask)
                                                              if fill and fill.secret else history[-1])):
            await reported
        learn, verdict = False, None
        state = await look()
        return True

    async def go_back(**which):
        """Stuck: back to the page where another link looked likely too, to take that one next. False if there is none."""
        nonlocal state, verdict, learn, went_back, forced
        fork = way_not_taken(forks, history, **which) if went_back < MAX_RETURNS and not settled and hasattr(session, "goto") else None
        if not fork:
            return False
        went_back += 1
        here = state["url"]
        try:
            await session.goto(page, fork["url"])
        except PlaywrightError:  # the page does not load any more: stuck where the run was
            if session.is_gone(page):
                raise
            return False
        history.append({"step": len(history) + 1, "action": f"Go back to try {fork['label']!r} instead", "kind": "back",
                        "role": None, "text": None, "text_source": None, "probability": round(fork["p"], 3),
                        "alternatives": [], "confidence": None, "decide_ms": 0, "at_ms": ms(), "url": here,
                        "target": None, "page_changed": True, "led_to": fork["url"]})
        if on_step and inspect.isawaitable(reported := on_step(each_string(history[-1], fill.mask)
                                                              if fill and fill.secret else history[-1])):
            await reported
        # a skill would learn the detour; and the other link may be in a menu
        learn, verdict, forced = False, None, fork
        state = await look()
        return True

    try:
        state = await look()
        first_text = state["text"]
        start_url = state["url"]
        while True:
            if decisions >= max_steps * 2 or len(history) >= max_steps:
                status, detail = "budget", f"{len(history)} actions / {decisions} decisions"
                break
            if detour is not None and len(history) - detour > MAX_DETOUR:
                status, detail = "blocked", "The other link led nowhere better."
                break
            way = forced and next((a for a in state["actions"] if a.get("kind") == "click" and a["label"] == forced["label"]
                                   and a.get("role") == forced["role"]), None)
            if way:
                decision = {"action": way, "operation": "CLICK", "probability": round(forced["p"], 3), "confidence": None,
                            "alternatives": [], "clicks": [], "usage": {}, "latency_ms": 0}
            else:
                # Scrolled past a question and back and forth after that: it is gone back to, and answered (2027-01-02,
                # GOV.UK: "for a full leave year" was at the top, and the run went up and down below it eleven times).
                here, asks, y = _page_of(state["url"]), open_question(goal, state), (state.get("scroll") or {}).get("y", 0)
                if asks:
                    passed_by[here] = y
                turned = back_and_forth(state, history)
                asks = asks and turned and state["marker"] not in scrolled_on
                view = {**state, "actions": [a for a in state["actions"] if a.get("kind") not in ("scroll", "wait")]} if asks else state
                if turned and not asks and here in passed_by and here not in gone_back:
                    gone_back.add(here)
                    delta = passed_by[here] - y
                    way = next((a for a in state["actions"] if a.get("id") == ("scroll_up" if delta < 0 else "scroll_down")), None)
                    decision = way and abs(delta) > 50 and {
                        "action": {**way, "delta": delta}, "operation": "SCROLL_UP" if delta < 0 else "SCROLL_DOWN", "probability": 1.0,
                        "confidence": None, "alternatives": [], "clicks": [], "usage": {}, "latency_ms": 0}
                else:
                    decision = None
                if (other := unlisted(state, history)) and (here, other[1]) not in singular:
                    singular.add((here, other[1]))
                    pending_text = ({k: v for k, v in field_context(goal, other[0], state, history).items() if k != "page"}, other[1],
                                    {"latency_ms": 0, "usage": {}, "billed": True})
                    decision = {"action": other[0], "operation": "TYPE_TEXT", "probability": 1.0, "confidence": None, "alternatives": [],
                                "clicks": [], "usage": {}, "latency_ms": 0}
                decision = decision or await choose(view, anchored(goal, start_url, state["url"]), history)
                if asks and (decision["operation"] != "CLICK" or decision["action"].get("role") != "radio"):
                    scrolled_on.add(state["marker"])  # the question is not what the goal needs now: everything is offered again
                    decisions += 1
                    timing["decide_ms"] += decision["latency_ms"]
                    add_usage(decide_usage, decision["usage"])
                    continue
            forced = None
            decisions += 1
            timing["decide_ms"] += decision["latency_ms"]
            add_usage(decide_usage, decision["usage"])
            action, operation = decision["action"], decision["operation"]
            if operation == "DONE" and not history and (one := [a for a in state["actions"] if a.get("role") == "link" and a.get(
                    "kind") == "click" and a["label"].strip().casefold() == goal.strip(" .!?").casefold()]) and only_looks(one[0]):
                action, operation = one[0], "CLICK"  # the goal is only the name of a link here ("ann visser"): open it
                decision = {**decision, "action": action, "operation": operation}
            if (operation == "CLICK" and doubts.get(_page_of(state["url"])) == UNSENT and pressed_already(action, state, history)):
                action, operation = {"kind": "done", "label": "DONE"}, "DONE"  # a second look must not send a form twice
                decision = {**decision, "action": action, "operation": operation}
            if operation in ("DONE", "BLOCKED") and (save := unsaved(goal, state, history) or uncalculated(state, history)
                                                     or operation == "DONE" and unsearched(goal, state, history)):
                action, operation = save, "CLICK"
                decision = {**decision, "action": action, "operation": operation}
            if operation == "CLICK" and guesses(action, decision.get("clicks") or []):
                action, operation = {"kind": "blocked", "label": "BLOCKED"}, "BLOCKED"
                decision = {**decision, "action": action, "operation": operation}
            last = history[-1] if history else None
            enter = next((a for a in state["actions"] if a.get("key") == "Enter"), None)
            if (enter and last and last["kind"] == "fill" and last["url"] == state["url"] and action is not enter
                    and (last.get("adds") and (operation in ("DONE", "BLOCKED") or action.get("kind") == "fill" and action["label"] == last["action"])
                         or searchlike(last) and operation == "CLICK" and (turns_page(action) or action["label"] == "Open " + last["action"]))):
                # Typed and not sent: the next item would overwrite it (2027-01-01, a to-do list: "Pay rent" was lost), and
                # the next page of a list is not the search that was typed for (20 pages of a shop, one by one).
                action, operation = enter, "KEY_ENTER"
                decision = {**decision, "action": action, "operation": operation}
            if (operation == "CLICK" and action["label"].startswith("Open ") and _page_of(state["url"]) not in typed_on
                    and (field := next((a for a in state["actions"] if a.get("kind") == "fill" and "Open " + a["label"] == action["label"]
                                        and a.get("node") == action.get("node") and a.get("role") != "combobox" and searchlike({**a, "action": a["label"]})), None))):
                # A click in a search box only puts the cursor there: type in it, as a person does (2027-01-01: half of
                # these runs clicked something else next, and never searched). Once per page; without a value, the click.
                typed_on.add(_page_of(state["url"]))
                try:
                    found = await field_text(field_context(goal, field, state, history))
                except (NeedsInput, MissingValue):
                    found = None
                if found and any(h["kind"] == "fill" and h["action"] == field["label"] and h.get("text") == found[0] for h in history):
                    found = None  # searched for already: the click may be after something else in it
                if found:
                    add_usage(decide_usage if found[1].get("billed") else text_usage, found[1].get("usage"))
                    text_calls += 1
                    timing["value_ms"] += found[1]["latency_ms"]
                    action, operation = field, "TYPE_TEXT"
                    decision = {**decision, "action": action, "operation": operation}
                    pending_text = ({k: v for k, v in field_context(goal, field, state, history).items() if k != "page"}, *found)
            again = (operation == "CLICK" and history and history[-1]["kind"] == "click" and history[-1]["page_changed"]
                     and history[-1]["action"] == action["label"] and history[-1]["url"] == state["url"]
                     and history[-1].get("role") == "button" and not only_looks(action)
                     and not stepper(action["label"]) and not _short_of_count(goal, history, state))
            if ((operation == "BLOCKED" or again or operation == "TYPE_TEXT" and starts_over(action, state, history)) and state["marker"] not in asked_met
                    and any(h["kind"] in ("click", "fill", "select", "key") for h in history)):
                # Nothing left to do is not the same as stuck: ask before waiting, looking further or guessing. And
                # before pressing the button that just worked once more (2026-12-31: a lamp put in the cart twice).
                asked_met.add(state["marker"])
                try:
                    met, used, took = await goal_met(goal, history, state, least=0.5 if again else enough(history, state))
                except Exception:  # noqa: BLE001  a bonus: without an answer the run goes on as it would
                    met, used, took = False, {}, 0
                add_usage(decide_usage, used)
                timing["decide_ms"] += took
                if met:
                    if await nearer():
                        continue
                    status, detail = "done", "every part of the goal has a step that did it"
                    break
            last = next((h for h in reversed(history) if h["kind"] not in ("scroll", "find", "wait")), None)
            if (operation == "BLOCKED" and len(history) not in asked_finished and last and last["kind"] != "back"
                    and last["page_changed"] and not last.get("looked")):
                # The goal check can't know what earlier pages showed ("the most expensive one"), nor see a message that is
                # not on screen. Asked once per step, before going back or trying other things, which could undo it.
                asked_finished.add(len(history))
                try:
                    did, used, took = await finished(goal, history, await _shown(session, page, state))
                except Exception:  # noqa: BLE001  a bonus, as above
                    did, used, took = False, {}, 0
                add_usage(decide_usage, used)
                timing["decide_ms"] += took
                if did:
                    status, detail = "done", "every part of the goal has a step that did it"
                    break
            if again and history[-1].get("row") == (action["item"][:70] if action.get("item") and action["item"] != action["label"] else None):
                # The same button of the same row: "Delete" of the next message is another one.
                # "The most expensive one" can't be confirmed on one product's page, and the button was pressed twice, as the
                # question above is asked once per page (2027-01-02, 5 of 7 runs). The answer is kept for this
                # press. Without the button on offer the model goes on, or says DONE.
                press = (len(history), action["label"])
                if press not in pressed_twice:
                    try:
                        pressed_twice[press], used, took = await twice(goal, history, state, action["label"])
                    except Exception:  # noqa: BLE001  a bonus, as above
                        pressed_twice[press], used, took = False, {}, 0
                    add_usage(decide_usage, used)
                    timing["decide_ms"] += took
                if pressed_twice[press]:
                    state, verdict = {**state, "actions": [a for a in state["actions"] if a is not action]}, None
                    continue
            if operation == "BLOCKED" and submitted and submitted[0] == _page_of(state["url"]):
                # A form was just sent from this page and the server has not answered yet (a sign-in redirects only
                # then): give it until SUBMIT_WAIT_SECONDS after the click before looking for other ways or giving up.
                # Only while the page is waiting for an answer: a button that sent nothing cost the full 30 s
                # (2026-12-31, every dead end after a click on a button).
                wait, busy, changed = getattr(session, "wait_for_change", None), getattr(session, "busy", None), False
                while wait and not changed and (busy is None or busy(page)):
                    left = SUBMIT_WAIT_SECONDS - (ms() - submitted[1]) / 1000
                    if left <= 0.5:
                        break
                    changed = await wait(page, state, left if busy is None else min(left, 2))
                    if busy is None:
                        break
                if changed:
                    state, verdict = await look(), None
                    continue
                submitted = None  # waited it out: the usual BLOCKED handling below
            if (operation == "BLOCKED" and history and _page_of(history[-1]["url"]) != _page_of(state["url"])
                    and _page_of(state["url"]) not in waited_on and hasattr(session, "wait_for_change")):
                # Just arrived: the part that matters may still be loading (2027-01-01, a shop: no "Add to cart" yet, and a
                # guess at "Cart" opened an empty one). Before looking elsewhere, not after.
                waited_on.add(_page_of(state["url"]))
                if await session.wait_for_change(page, state, ARRIVAL_WAIT_SECONDS):
                    state, verdict = await look(), None
                    continue
            if operation == "BLOCKED" and _page_of(state["url"]) not in menus_on:
                # Stuck: before giving up, look inside the page's closed menus and scroll boxes too (the page the goal
                # needs is often one link away, under a menu such as "Docs"). Once per page, and only if it has any.
                menus_on.add(_page_of(state["url"]))
                wider = await look()
                if any(_hidden(a) or a.get("id") == "key_enter" for a in wider["actions"]):
                    state, verdict = wider, None
                    continue
            if operation == "BLOCKED" and useless and _page_of(state["url"]) not in retried_on:
                # Blocked right after a step that changed nothing (a link that goes nowhere): that step is no way
                # forward, but another control may be. Decide once more without it.
                retried_on.add(_page_of(state["url"]))
                narrower = {**state, "actions": [a for a in state["actions"] if not _is_useless(a, state, useless)]}
                if any(a.get("kind") in ("click", "fill", "select") for a in narrower["actions"]):
                    state, verdict = narrower, None
                    continue
            if history and history[-1]["kind"] == "fill" and (pick := _typed_suggestion(history[-1], state)) \
                    and decision["action"].get("label") != pick["label"] and pick["label"] not in picked_suggestions \
                    and not irreversible(pick):
                # Typed "Amsterdam Centraal" and the list offers exactly that: choose it, as a person does. Many
                # forms take only a value picked from their list.
                picked_suggestions.add(pick["label"])
                action, operation = pick, "CLICK"
                decision = {**decision, "action": action, "operation": operation}
            if operation == "DONE" and (again := _short_of_count(goal, history, state)):
                # "Click Add exactly three times": counting repeats on a page is easy to get wrong, the history is not.
                action, operation = again, "CLICK"
                decision = {**decision, "action": action, "operation": operation}
            if (operation in ("DONE", "CLICK") and (again := _short_of_number(goal, counter, history, state))
                    and action.get("label") != again["label"]):
                action, operation = again, "CLICK"
                decision = {**decision, "action": action, "operation": operation}
            if (operation == "BLOCKED" and len(history) > 1 and history[-1]["kind"] == "fill"
                    and history[-2]["action"].startswith("Double-click › ")
                    and (enter := next((a for a in state["actions"] if a.get("key") == "Enter"), None))):
                # A name typed in a field that a double click opened in place: Enter is what saves it.
                action, operation = enter, "KEY_ENTER"
                decision = {**decision, "action": action, "operation": operation}
            if operation == "BLOCKED" and (more := _feed_grows(history, state)):
                # A feed that loads more as it scrolls: the last scroll brought new content and the page goes on.
                action, operation = more, "SCROLL_DOWN"
                decision = {**decision, "action": action, "operation": operation}
            fallback = next((f for f in decision.get("fallback") or [] if f["probability"] >= FALLBACK_MIN
                             and not _tried_here(f["action"], state, history) and only_looks(f["action"])
                             and not someone_elses(f["action"], state, named)
                             and not _is_useless(f["action"], state, useless)), None) if operation == "BLOCKED" else None
            if fallback and _page_of(state["url"]) not in fell_back:
                # BLOCKED while a click the model itself rated was never tried on this page (a row's menu next to a
                # link that went nowhere, a pager): try that click once before giving up. Once per page, and only a
                # click that looks: a guess never sends a form or changes a setting (2026-12-31: it played a wrong
                # move in tic-tac-toe, 3 of 3, rated 0.13-0.15; good guesses rate no higher, so the score can't tell).
                fell_back.add(_page_of(state["url"]))
                action, operation = fallback["action"], "CLICK"
                decision = {**decision, "action": action, "operation": operation,
                            "probability": fallback["probability"]}
            if operation == "BLOCKED" and _page_of(state["url"]) not in waited_on:
                waited_on.add(_page_of(state["url"]))
                wait = getattr(session, "wait_for_change", None)  # a scripted test session may not have it
                if wait and await wait(page, state, BLOCKED_WAIT_SECONDS):
                    state, verdict = await look(), None
                    continue
            if (operation == "DONE" and len(doubts) < MAX_DOUBTS + (detour is not None) and _page_of(state["url"]) not in doubts
                    and all(h["kind"] in ("scroll", "find", "wait", "back") or h.get("looked") for h in history)):
                # A page that is nearly the one asked for reads as done (2027-01-01, sites it had not seen: 8 of 120 runs
                # ended on a wrong page). One more question; only where the run just looked around, so that going on
                # cannot do anything twice.
                try:
                    met, said, used, took = await second_look(goal, history, state)
                except Exception:  # noqa: BLE001  a bonus: without an answer DONE stands
                    met, said, used, took = True, {}, {}, 0
                add_usage(decide_usage, used)
                timing["decide_ms"] += took
                if not met:
                    doubts[_page_of(state["url"])] = OTHER_KIND if said.get("kind", 0) >= KIND_MIN else NEXT_DOOR if said.get(
                        "neighbour", 0) >= NEIGHBOUR_MIN else (
                        "This page was checked and is probably not what the goal asks for: compare its title and address "
                        "with the goal, and look for the exact page or item. DONE only if it is right after all.")
                    state, verdict = {**state, "doubt": doubts[_page_of(state["url"])]}, None
                    continue
            if (operation == "DONE" and _page_of(state["url"]) not in finish_checked and _page_of(state["url"]) not in doubts
                    and len(doubts) < MAX_DOUBTS and something_entered(history)):
                # Something typed or chosen that the page never took in (no Calculate, no Save) reads as done: the values are
                # there. Asked once per page. The button it names is pressed; one that can't be taken back is left to the model, which
                # decides again with that said, and its second DONE stands.
                finish_checked.add(_page_of(state["url"]))
                try:
                    left, send, used, took = await unfinished(goal, history, state, before_entry is not None and
                                                              _said(before_entry, history) == _said(state["text"], history))
                except Exception:  # noqa: BLE001  a bonus: without an answer DONE stands
                    left, send, used, took = 0, None, {}, 0
                add_usage(decide_usage, used)
                timing["decide_ms"] += took
                if left >= UNFINISHED_MIN and send and not irreversible(send):
                    action, operation = send, "CLICK"
                    decision = {**decision, "action": action, "operation": operation}
                elif left >= UNFINISHED_MIN:
                    doubted_at = len(history)
                    doubts[_page_of(state["url"])] = UNSENT
                    state, verdict = {**state, "doubt": UNSENT}, None
                    continue
            if operation in {"DONE", "BLOCKED"}:
                # The same verdict twice in a row on the same URL stands even if the page is still changing (late
                # widgets, live counters): deciding again would cost another full request for the same answer.
                if verdict != (operation, state["url"]) and not await session.fresh(page, state):
                    verdict = (operation, state["url"])
                    stale.append(Said(f"{ms()}ms {operation}: page changed before completion [",
                                      Quote(getattr(session, "last_diff", ""), bare=True), "]"))  # what changed
                    state = await look()
                    continue
                if operation == "DONE" and await nearer():
                    continue
                if operation == "DONE" and doubts.get(_page_of(state["url"]), UNSENT) != UNSENT:
                    # Doubted, and called done again. 2027-01-02, sites not seen before: 6 of 11 wrong endings were doubted
                    # like this, and a better link had often been on screen. One try; no better, and the run ends here.
                    first = {"url": state["url"], "label": state.get("title") or state["url"], "on": state["url"]}
                    if detour is None and await go_back(least=DETOUR_MIN):
                        settled, detour = first, len(history)
                        continue
                    if detour is not None and _page_of(state["url"]) != _page_of(settled["url"]):
                        status, detail = "blocked", "The other page was doubted too."
                        break
                if operation == "BLOCKED" and await go_back():
                    continue
                status = operation.lower()
                if status == "done" and (doubt := doubts.get(_page_of(state["url"]))) and (doubt != UNSENT or doubted_at == len(history)):
                    reason, detail = "unsure", "probably done: a second look was not sure of it, so check the page"
                if status == "blocked" and (void := no_value.get(_page_of(state["url"]))):
                    status, detail = "needs_input", Said("No value in the goal for field: ", Quote(void, bare=True))
                break
            verdict = None
            if (void := no_value.get(_page_of(state["url"]))) and _submits(action) and not only_looks(action) \
                    and not (history and searchlike(history[-1])):
                # A form is not sent with the field left empty that the goal has no value for.
                status, detail = "needs_input", Said("No value in the goal for field: ", Quote(void, bare=True))
                break
            if (action.get("kind") == "click" and decision.get("probability", 1) < UNSURE_CLICK
                    and _page_of(state["url"]) not in checked_on and len(checked_on) < MAX_ANSWER_CHECKS):
                # Unsure where to click next: the goal may be done on this page already (the decision model rarely
                # says DONE for a goal that only asks to read). Asked once per page, before the click leaves it.
                checked_on.add(_page_of(state["url"]))
                evidence, info = await _check_answered(goal, start_url, await _shown(session, page, state), history)
                if info:
                    text_calls += 1
                    timing["value_ms"] += info["latency_ms"]
                    add_usage(text_usage, info.get("usage"))
                if evidence:
                    status, detail = "done", Said("the page shows what the goal asks for: ", Quote(evidence))
                    break
                last = history[-1] if history else None
                if (not info and last and last["kind"] == "click" and _page_of(last["url"]) != _page_of(state["url"])
                        and state["marker"] not in asked_met):
                    # Just arrived, and no clear way on: this may be the page the goal asked for (2027-01-01: the right
                    # invoice was open, and the run went through all the others, 6 of 30).
                    asked_met.add(state["marker"])
                    try:
                        met, used, took = await goal_met(goal, history, state, least=enough(history, state))
                    except Exception:  # noqa: BLE001  a bonus, as above
                        met, used, took = False, {}, 0
                    add_usage(decide_usage, used)
                    timing["decide_ms"] += took
                    if met:
                        if await nearer():
                            continue
                        status, detail = "done", "every part of the goal has a step that did it"
                        break
            back = None if ranked else opened(goal, seen)
            if back and back[1] not in returned and any(
                    h.get("action") == action.get("label") and _page_of(h.get("url")) == _page_of(state["url"])
                    and _page_of(h.get("led_to")) == back[1] for h in history):
                returned.add(back[1])  # compared, and back to the best one: once, and no circle
            elif _retraces(action, state, history):
                # Back on a page, about to take a click that already led away from it: a circle. Decide again without
                # the clicks that retrace a path; with no other control left, the run is blocked, not out of budget.
                state = {**state, "actions": [a for a in state["actions"] if not _retraces(a, state, history)]}
                if any(a.get("kind") in ("click", "fill", "select") for a in state["actions"]):
                    continue
                if await go_back():
                    continue
                status, detail = "blocked", "The only moves left repeat a path already taken."
                break
            if (action.get("kind") == "click" and decision.get("probability", 1) < SURE_UNDO and undoes(action, state, history)
                    and (_page_of(state["url"]), action["label"]) not in kept):
                # It was switched as the goal asked; what is left is to save it (2027-01-01: on and off, 6 of 30).
                kept.add((_page_of(state["url"]), action["label"]))
                state = {**state, "actions": [a for a in state["actions"] if not undoes(a, state, history)]}
                if any(a.get("kind") in ("click", "fill", "select") for a in state["actions"]):
                    continue
            if _is_useless(action, state, useless):
                # The same step again, where it changed nothing last time: offer the page without it, once.
                state = {**state, "actions": [a for a in state["actions"] if a.get("label") != action["label"]
                                              or a.get("kind") != action["kind"]]}
                if any(a.get("kind") in ("click", "fill", "select") for a in state["actions"]):
                    continue
            ask_first = confirm and not (approved and same_control(approved, [action]))
            if ask_first and not (ask_first := needs_asking(action, history)) and unclear(action):
                # "Proceed" does not say whether it opens a page or places the order: the model is asked. No answer: ask the person.
                at = (_page_of(state["url"]), action["label"], action.get("item"), state.get("text"))
                if at not in risks:
                    try:
                        risks[at], used, took = await risky(goal, action, state)
                    except Exception:  # noqa: BLE001
                        risks[at], used, took = 1, {}, 0
                    add_usage(decide_usage, used)
                    timing["decide_ms"] += took
                ask_first = risks[at] >= RISKY_MIN
            if ask_first:
                asked = pending_step(action, state["actions"], history)
                why = why_asked(asked)
                if approve is None:
                    status, pending, detail = "needs_confirmation", asked, why
                    break
                if not await ask(approve, asked, why):
                    status, detail = "cancelled", Said("not confirmed: ", Quote(action["label"][:80]))
                    break
                # The page may have moved on while the person decided: look again and find the same control.
                approved = asked
                state = await look()
                action = same_control(approved, state["actions"])
                if action is None:
                    continue  # decided again on the new page; this control is not asked about twice
            # A check that the visitor is a person is for a person: Jet does not tick it, and does not send a form past an
            # unticked one (2027-01-02, a sign-up: sent, refused, then ticked by Jet and refused again). The run ends
            # with what was filled in left in place, so whoever takes over only has the check to do.
            check = action if human_check(action) else None
            if (not check and action.get("kind") == "click" and action.get("role") == "checkbox"
                    and (spot := (_page_of(state["url"]), action["label"])) not in asked_human and len(asked_human) < 4):
                asked_human.add(spot)
                try:
                    is_check, used, took = await is_human_check(action, state)
                except Exception:  # noqa: BLE001  a bonus: without it the word list decides
                    is_check, used, took = False, {}, 0
                add_usage(decide_usage, used)
                timing["decide_ms"] += took
                check = action if is_check else None
            if not check and _submits(action):
                check = next((a for a in state["actions"] if a.get("checked") == "false" and human_check(a)), None)
            if check:
                status, reason = "blocked", "bot_check"
                detail = Said("The page asks to confirm that a person is visiting (", Quote(check["label"], bare=True),
                              "). That is left to a person: it was not ticked, and nothing was sent past it.")
                break
            text = text_info = None
            if action["label"].startswith("Pages › ") and names:
                # About to turn the page. The pager is offered from any screen, so the rest of this page may not have
                # been looked at: what the goal names can be further down (2026-12-31: walked past it, 3 of 3).
                name = await _below(session, page, state, [n for n in names if sought.get(n, 0) < 3])
                if name and (_page_of(state["url"]), name) not in sought:
                    sought[name] = sought.get(name, 0) + 1
                    sought[(_page_of(state["url"]), name)] = 1
                    action, text = {"id": "find_text", "kind": "find", "label": "Jump to a name from the goal further "
                                    "down this page"}, name
                    decision = {**decision, "action": action, "operation": "FIND_TEXT", "alternatives": []}
            try:
                if text is None and action["kind"] in ("fill", "find"):
                    context = field_context(goal, action, state, history)
                    # The value comes from the goal, the field and the steps so far, not from the rest of the page:
                    # when the step is decided again because the page changed (a field that opened), reuse it.
                    key = {k: v for k, v in context.items() if k != "page"}
                    if pending_text and pending_text[0] == key:
                        text, text_info = pending_text[1], pending_text[2]
                    else:
                        kind = None
                        if (action["kind"] == "fill" and not action.get("date") and not SLOT.search(goal or "")  # {{slots}}: the values are given
                                and not searchlike({**action, "action": action["label"]})):
                            # "Random but unique credentials": made in code, once per run (values.py). A model asked for
                            # them types John Doe, johndoe@example.com (2027-01-02).
                            try:
                                if invent is None:
                                    invent, used, took = await asks_made_up(goal)
                                    add_usage(decide_usage, used)
                                    timing["value_ms"] += took
                                if invent:
                                    kind, used, took = await made_up_kind(context, KINDS)
                            except Exception:  # noqa: BLE001  without an answer the goal's own words are used, as before
                                invent, kind = bool(invent), None
                        if kind:
                            text, text_info = made.value(kind), {"model": "made up", "latency_ms": took, "usage": used, "billed": True}
                        else:
                            text, text_info = await field_text(context)
                        text_calls += 1
                        timing["value_ms"] += text_info["latency_ms"]
                        add_usage(decide_usage if text_info.get("billed") else text_usage,
                                  text_info.get("usage"))
                        if action["kind"] == "fill":
                            text = without_unit(next_of(text, action, state, history), action, state)
                        if action.get("role") == "spinbutton":
                            text = as_number(text)
                        pending_text = (key, text, text_info)
                # a {{slot}} the model chose is typed as its value; the trace keeps the token
                if action["kind"] == "click":
                    await note_links()
                if (action["kind"] in ("fill", "select") or action.get("checked") is not None) and not something_entered(history):
                    before_entry = state["text"]
                keys_to_press, where = await typed_where(session, page, action, fill, text) if fill else (text, {})
                await session.act(page, state, action, keys_to_press, **where)
            except WrongSite as e:
                status, reason, detail = "blocked", "wrong_site", str(e)
                break
            except MissingValue as e:
                status, detail = "needs_input", Said("No value given for ", Quote(token(str(e)), bare=True))
                break
            except NeedsInput as e:
                if action["kind"] == "find":  # the goal names no place to jump to: nothing happens, the loop sees that
                    pending_text, text = None, None
                elif (here := _page_of(state["url"])) not in no_value and not any(
                        h["kind"] in ("fill", "select") and _page_of(h["url"]) == here for h in history):
                    # Nothing was typed here yet: this may not be the field that was meant (2027-01-01, github.com: the
                    # search box was still opening, and a sign-up form further down asks for an email address).
                    no_value[here] = action["label"]
                    if history and history[-1]["kind"] == "click" and hasattr(session, "wait_for_change"):
                        await session.wait_for_change(page, state, 1.5)
                    state = await look()
                    continue
                else:
                    status, detail = "needs_input", Said("No value in the goal for field: ", Quote(str(e), bare=True))
                    break
            except StalePage as e:
                stale.append(Said(f"{ms()}ms {action['kind']} ", Quote(action["label"][:40]), f": {e} [",
                                  Quote(getattr(session, "last_diff", ""), bare=True), "]"))  # what changed
                late = (_page_of(state["url"]), action["label"])
                redrawn[late] = redrawn.get(late, 0) + 1
                if not (action["kind"] == "click" and redrawn[late] >= 3 and hasattr(session, "press_live")
                        and not _hidden(action) and not action.get("frame") and await session.press_live(page, action)
                        or action.get("menu") is not None and redrawn[late] >= 3 and await open_address(action)):
                    if redrawn[late] >= (3 if _hidden(action) else 6):
                        # Chosen again and again, and it can't be pressed: without it the run goes on another way
                        # (2027-01-01, sass-lang.com: a menu that did not open, until the time was up).
                        unreachable.add(late)
                    state = await look()
                    continue
            if any(action.get(k) for k in ("drag", "gesture", "below")):
                learn = False  # a skill knows no such step
            pending_text, approved = None, None
            history.append({
                "step": len(history) + 1,
                "action": action["label"],
                "kind": action["kind"],
                "role": action.get("role"),
                **({k: True for k in ("searches", "adds") if action.get(k)}),
                **({"was": action["checked"], "item": action.get("item")} if action.get("checked") is not None else {}),
                **({"row": action["item"][:70]} if action.get("item") and action["item"] != action["label"]
                   and sum(a["label"] == action["label"] for a in state["actions"]) > 1 else {}),
                "text": text,
                # who wrote `text`: the text model, or the decision model choosing from the goal's words (with its probability)
                "text_source": text_info and {k: text_info[k] for k in ("model", "probability") if k in text_info},
                "probability": decision["probability"],
                "alternatives": decision["alternatives"],
                "confidence": decision["confidence"],
                "decide_ms": decision["latency_ms"],
                "at_ms": ms(),
                "url": state["url"],  # where the action happened; with led_to, the model can see navigation circles
                "target": target_info(action, state["actions"]),  # how a skill finds this control again
            })
            typed = history[-2] if len(history) > 1 else None
            if (action["kind"] == "click" and only_looks(action) or action["kind"] == "fill" and searchlike(history[-1])
                    or typed and typed["kind"] == "fill" and typed.get("looked") and _submits(action)
                    and not irreversible(action)):
                history[-1]["looked"] = True  # a search looks too: the field, and what sends it
                # Not another page of the same list: that is no other way, and it used up both returns (2027-01-01,
                # Gutenberg: twice back for "Next", never for "Popular" on the front page).
                forks += [{"url": state["url"], "label": a["label"], "role": a.get("role"), "p": p, "step": len(history) - 1}
                          for a, p in decision.get("clicks") or [] if p >= DETOUR_MIN and a["label"] != action["label"]
                          and a.get("role") == "link" and only_looks(a) and not a.get("frame")
                          and not turns_page(a)]
            new_state = await look(after=action)
            if getattr(session, "missed", False) is True:
                history[-1]["result"] = "not pressed: something appeared over it at that moment, so it still has to be done"
            if action.get("drag") and hasattr(session, "dropped") and await session.dropped(page, action):
                what, where = action["label"].removeprefix("Drag › ").rsplit(" → ", 1)
                history[-1]["result"] = f"{what} is now in {where}"  # the page's text does not show columns
            if files := getattr(page, "_ca_files", None):
                history[-1]["downloaded"], page._ca_files = ", ".join(files)[:200], []
            history[-1]["page_changed"] = new_state["marker"] != state["marker"]
            if typed_in_vain(history):
                unreachable.add((_page_of(new_state["url"]), action["label"]))
                new_state = {**new_state, "actions": [a for a in new_state["actions"] if a["label"] != action["label"]]}
            counter = _counted(state["text"], new_state["text"], action)
            if not history[-1]["page_changed"] and action["kind"] == "click" and hasattr(session, "opened_tab"):
                # The click opened a tab of its own (target=_blank): the task goes on there. Not when this page moved on
                # as well: then the new tab is an advertisement.
                if tab := await session.opened_tab(page):
                    page._ca_followed = page = tab
                    learn, new_state = False, await look()  # a skill replays in one tab
                    history[-1].update(page_changed=True, new_tab=True)
            if action["kind"] == "scroll":
                history[-1]["grew"] = (new_state.get("scroll") or {}).get("height", 0) > \
                    (state.get("scroll") or {}).get("height", 0)
            if not history[-1]["page_changed"] and action["kind"] in ("click", "fill"):
                # Nothing happened: the same step is not tried again on this page (it would change nothing again).
                useless.add(_useless_key(action, state))
            elif history[-1]["page_changed"]:
                useless.clear()
            if action["kind"] == "scroll" and not history[-1]["page_changed"]:
                # It moved nothing: behind a dialog, or at the end. Something else is needed until the page changes.
                dead_scroll = (new_state["marker"], action["id"])
                new_state = {**new_state, "actions": [a for a in new_state["actions"] if a.get("id") != action["id"]]}
            history[-1]["led_to"] = new_state["url"]
            if _page_of(new_state["url"]) != _page_of(state["url"]):
                submitted = None
            elif _submits(action):
                submitted = (_page_of(state["url"]), ms())
            state = new_state
            # a secret the page put in its address is in the step too (`led_to`): what is reported leaves without it
            shown_step = each_string(history[-1], fill.mask) if fill and fill.secret else history[-1]
            if on_step and inspect.isawaitable(reported := on_step(shown_step)):
                await reported
            scrolls = history[-MENU_SCROLL_STREAK:]
            if (len(scrolls) == MENU_SCROLL_STREAK and all(h["kind"] == "scroll" for h in scrolls)
                    and _page_of(state["url"]) not in menus_on):
                # Scrolling on and on is searching: the menus may hold the way there.
                menus_on.add(_page_of(state["url"]))
                state = await look()
            last = history[-3:]
            if len(last) == 3 and all(not h["page_changed"] and h["kind"] != "wait" for h in last):
                if await go_back():
                    continue
                status, detail = "blocked", "Three actions in a row did not change the page."
                break
            if len(history) >= MAX_SCROLL_STREAK and all(h["kind"] == "scroll" for h in history[-MAX_SCROLL_STREAK:]):
                if await go_back():
                    continue
                status, detail = "blocked", f"Scrolled {MAX_SCROLL_STREAK} times in a row without finding the goal."
                break
        if settled and status in ("blocked", "budget") and (detour is not None or just_looked(history)):
            # The other page was no better: end on the one the run had already found.
            if _page_of(state["url"]) == _page_of(settled["url"]) or await open_instead(settled):
                status, detail = "done", "the page found first is the closest to what the goal asks for"
                if doubts.get(_page_of(settled["url"]), UNSENT) != UNSENT:
                    reason, detail = "unsure", "probably done: a second look was not sure of it, so check the page"
        if status in ("blocked", "budget") and reason is None:
            try:
                reason, used, took = await why_stopped(goal, history, state)
            except Exception:  # noqa: BLE001  it only explains the stop
                reason, used, took = None, {}, 0
            add_usage(decide_usage, used)
            timing["decide_ms"] += took
        elapsed = ms()

        async def look_again():
            try:
                return await second_look(goal, history, state) if status == "done" and history else None
            except Exception:  # noqa: BLE001  a bonus: without an answer the result says nothing about it
                return None
        markdown, last_look = await asyncio.gather(session.settled_markdown(page), look_again())  # no time of its own
        chunks = split_chunks(markdown)
        # The answer is where the run ended: rank the blocks around the final screen. A run that did not finish has
        # no answer to rank, so it returns what was on screen without a ranking request.
        start = screen_anchor(chunks, state["text"])
        window = chunks[start:start + MAX_RANKED_BLOCKS]
        if status == "blocked" and not history:
            # Nothing left to do is not the same as stuck: a goal that only asks to read something is BLOCKED by the
            # decision model once the answer is on screen. The text model checks the page against the goal. Only a
            # run that took no step: after a walk across pages it judged the wrong page as the answer (w03,
            # 2026-12-15: "the heading of the page it opens" answered from the About page two clicks later).
            shown = {"url": state["url"], "title": state.get("title") or "",
                     "text": "\n\n".join(window) or state["text"]}
            evidence, info = await _check_answered(goal, start_url, shown, history)
            if info:
                text_calls += 1
                timing["value_ms"] += info["latency_ms"]
                add_usage(text_usage, info.get("usage"))
            if evidence:
                status, reason, detail = "done", None, Said("the page shows what the goal asks for: ", Quote(evidence))
        if status == "done":
            scores, rank_usage = await rank_blocks(goal, window)
            add_usage(decide_usage, rank_usage)
            if last_look:
                add_usage(decide_usage, last_look[2])
                look_said = last_look[1]
                if look_said["doubt"] and reason is None:
                    reason, detail = "unsure", "probably done: a second look was not sure of it, so check the page"
            try:
                best = sorted(range(len(scores)), key=lambda i: -scores[i])[:3]
                quote, used, took = await quote_for(goal, [window[i] for i in best if scores[i] >= 0.5] or [window[i] for i in best[:1]])
            except Exception:  # noqa: BLE001  the answer is in the markdown all the same
                quote, used, took = None, {}, 0
            add_usage(decide_usage, used)
            timing["decide_ms"] += took
            quote = {**quote, "url": page.url} if quote and reason is None else None
            elapsed = ms()
        title = "" if getattr(page, "_ca_dialog", None) is not None else await page.title()
        if status == "done":
            found = best_list(await session.lists(page))  # the page's list of results, read with no model
            items = found["rows"] if found else []
            if learn:
                captured = await capture.stop()
                learned = {"end": {"url": page.url, "title": title, "lines": end_lines(first_text, state["text"])},
                           "list": {"item": found["item"], "fields": found["fields"]} if found else None,
                           "shortcut": find_shortcut(captured, found["rows"], page.url) if found else None}
    except (BrowserClosed, PlaywrightError, StalePage) as e:
        # The user (or something else) closed the browser or the tab mid-task: report it, keep the trace.
        if not session.is_gone(page):
            raise
        what = "browser was closed" if session.closed else "tab was closed or crashed"
        status, detail = "error", f"the {what} during the task ({type(e).__name__})"
        elapsed, window, scores, title = ms(), [], [], ""
    finally:
        if capture is not None:
            await capture.stop()  # idempotent: also when the run ended early or with an error
    ranked = sorted(range(len(scores)), key=lambda i: -scores[i])
    keep = [i for i in ranked if scores[i] >= 0.5][:TOP_BLOCKS] or ranked[:3] or list(range(min(3, len(window))))
    result = {
        "status": status,
        "reason": reason,
        "detail": detail,
        "url": page.url,
        "title": title,
        "quote": quote,
        "elapsed_ms": elapsed,
        "actions": len(history),
        "decisions": decisions,
        "text_calls": text_calls,
        "timing": {**timing, "browser_ms": elapsed - timing["decide_ms"] - timing["value_ms"]},
        "usage": {**decide_usage, "estimated_usd": round(estimate_usd(decide_usage["input_tokens"]), 6),
                  "text_model": text_usage},
        "stale": stale,
        "trace": history,
        "markdown": await resolve_redirects(
            "\n\n".join(window[i] for i in sorted(keep)),
            page.context.request if session.direct and not session.is_gone(page) else None,
        ),
        "block_scores": [round(scores[i], 3) for i in sorted(keep)] if scores else [],  # empty: not ranked
        "items": items,
        **({"second_look": look_said} if look_said else {}),
        **({"made_up": dict(made.values)} if made.values else {}),  # what was typed for "random" values: needed to sign in again
        **({"pending": pending} if pending else {}),
        **({"learned": learned} if learned else {}),
    }
    return result


async def step(session, page, state=None, op=None, target=None, instruction=None, text=None):
    """One action outside the loop, for a caller taking over a task (the MCP `act` tool).

    By index: `op` + `target` as shown in `state`, the snapshot the caller looked at. No model call; `text` is
    typed exactly as given. By instruction: the page is observed and the decision model picks one step for
    `instruction`; a field without `text` gets its value the usual way (from the instruction's own words).
    A page that changed since `state` raises StalePage and nothing is done: the caller looks again.
    """
    if (op is None) == (instruction is None):
        raise ValueError("give either op (with target) or instruction")
    usage = {"input_tokens": 0, "output_tokens": 0, "requests": 0}
    decision = None
    if op:
        if state is None:
            raise ValueError("no snapshot of this tab yet: call snapshot first")
        _, targets, controls = page_view(state, [])
        action = resolve(targets, controls, op.upper(), None if target is None else str(target))
        if action["kind"] in ("fill", "find") and text is None:
            raise ValueError(f"{op.upper()} needs text: " + ("the value to type" if action["kind"] == "fill"
                                                                else "the words to jump to"))
    else:
        state = await session.observe(page)
        decision = await choose(state, instruction, [])
        add_usage(usage, decision["usage"])
        action = decision["action"]
        if decision["operation"] in {"DONE", "BLOCKED"}:
            return {"executed": False, "action": action, "decision": decision, "text": None, "state": state,
                    "page_changed": False, "usage": usage}
        if action["kind"] in ("fill", "find") and text is None:
            text, info = await field_text(field_context(instruction, action, state, []))  # NeedsInput propagates
            if info.get("billed"):
                add_usage(usage, info.get("usage"))
    await session.act(page, state, action, text)
    new_state = await session.observe(page, after=action)
    return {"executed": True, "action": action, "decision": decision, "text": text, "state": new_state,
            "page_changed": new_state["marker"] != state["marker"], "usage": usage}
