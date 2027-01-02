"""A question the goal answers is answered, not scrolled past; a page with a running clock is a settled page."""

import asyncio

from clearcote_jet.agent import back_and_forth, open_question
from clearcote_jet.browser import Session

URL = "https://x.test/holiday"
GOAL = "Work out the holiday for someone who works 4 days a week, for a full leave year."


def radio(label, checked="false", **more):
    return {"kind": "click", "role": "radio", "label": label, "checked": checked, **more}


def scrolls(*ways, url=URL):
    return [{"kind": "scroll", "action": f"Scroll {w}", "url": url} for w in ways]


def test_an_open_question_named_in_the_goal():
    assert open_question(GOAL, {"url": URL, "actions": [radio("for a full leave year"), radio("for someone starting part way")]})
    answered = {"url": URL, "actions": [radio("for a full leave year", "true"), radio("for someone starting part way")]}
    other = {"url": URL, "actions": [radio("Very satisfied"), radio("Dissatisfied")]}
    for state in (answered, other, {"url": URL, "actions": []}):
        assert not open_question(GOAL, state)


def test_back_and_forth_on_this_page_only():
    state = {"url": URL}
    assert back_and_forth(state, scrolls("down", "down", "up"))
    assert not back_and_forth(state, scrolls("down", "down"))  # still looking further
    assert not back_and_forth(state, scrolls("down", "up", url="https://x.test/other"))
    assert not back_and_forth(state, [*scrolls("down", "up"), {"kind": "click", "action": "Continue", "url": URL}])


class Keys:
    def __init__(self, page):
        self.page, self.pressed = page, []

    async def press(self, key):
        self.pressed.append(key)
        if key == "Escape" and self.page.empties:
            self.page.value = ""

    async def type(self, text):
        self.page.value = text


class Page:
    def __init__(self, other, empties=False):
        self.value, self.other, self.empties, self.keyboard = "vegetarian lasagne", other, empties, Keys(self)

    async def evaluate(self, code):
        return (self.value if self.other else None) if code.startswith("()") else self.value


def test_enter_sends_what_was_typed_not_another_suggestion():
    enter = {"kind": "key", "key": "Enter"}
    for other, empties, keys in ((True, False, ["Escape", "Enter"]), (True, True, ["Escape", "Enter"]), (False, False, ["Enter"])):
        page = Page(other, empties)
        asyncio.run(Session._act(Session.__new__(Session), page, {}, enter))
        assert page.keyboard.pressed == keys and page.value == "vegetarian lasagne"


def test_a_running_clock_is_a_settled_page(monkeypatch):
    session, reads = Session.__new__(Session), []

    async def markdown(page):
        reads.append(1)
        return f"Tokyo 17:44:{len(reads):02d}"

    session.markdown, session.check_open = markdown, lambda page: None
    assert asyncio.run(session.settled_markdown(None, quiet=0.05, cap=5, every=0.02)) == f"Tokyo 17:44:{len(reads):02d}"
    assert len(reads) < 10
