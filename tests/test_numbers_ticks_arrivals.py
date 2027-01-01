"""Numbers in words, a tick that is not put back, and no guess on somebody else's row."""

import pytest

from clearcote_jet import agent
from clearcote_jet.agent import someone_elses, undoes
from clearcote_jet.describe import as_number, lookalike, unsaved


@pytest.mark.parametrize(("said", "typed"), [
    ("two", "2"), ("TWO", "2"), ("a couple", "2"), ("half a dozen", "6"), ("a dozen", "12"), ("twee", "2"), ("zwölf", "12"),
    ("twenty-five", "25"), ("thirty", "30"), ("35 degrees", "35"), ("€500", "500"), ("2 green", "2"), ("7", "7"), ("-3", "-3"),
    ("1.5", "1.5"), ("2 or 3", "2 or 3"), ("two or three", "two or three"), ("green", "green"), ("{{count}}", "{{count}}"),
    ("", ""), (None, None)])
def test_a_number_field_gets_digits(said, typed):
    assert as_number(said) == typed


def test_a_tick_this_run_changed_is_not_put_back():
    page = {"url": "https://x.test/settings"}
    box = {"kind": "click", "role": "checkbox", "label": "Offers", "checked": "false"}
    done = [{"kind": "click", "action": "Offers", "url": page["url"], "was": "true", "item": None}]
    assert undoes(box, page, done)
    assert not undoes({**box, "checked": "true"}, page, done)  # the page put it back itself: it can be changed again
    assert not undoes({**box, "label": "Orders"}, page, done) and not undoes(box, page, [])
    assert not undoes(box, {"url": "https://x.test/other"}, done)
    assert not undoes({"kind": "click", "label": "Offers"}, page, done)


def test_no_guess_on_the_row_of_somebody_else():
    rows = [{"kind": "click", "label": "Open profile", "item": f"{n} Open profile"} for n in ("Karin Bosch", "Karin Bos")]
    state = {"actions": rows}
    assert someone_elses(rows[0], state, ["Karin Bos"]) and not someone_elses(rows[1], state, ["Karin Bos"])
    assert not someone_elses(rows[0], state, []) and not someone_elses(rows[0], {"actions": rows[:1]}, ["Karin Bos"])


def test_a_name_that_only_looks_like_the_one_asked_for():
    for row in ("Karin Bosch Open profile", "Karim Bos Open profile", "Carin Boss Open profile"):
        assert lookalike(row, ["Karin Bos"]), row
    for row in ("Karin Bos Open profile", "karin bos, Delft", "Jan de Wit Open profile", "Room 12", ""):
        assert not lookalike(row, ["Karin Bos"]), row
    assert lookalike("#1044 Ann €20", ["#1043"]) and not lookalike("#1043 Ann €20", ["#1043"])
    assert not lookalike("Green Mugs €8", ["Green Mug"]) and not lookalike(None, ["Karin Bos"])


def test_settings_are_saved_after_a_tick():
    save, ticked = {"kind": "click", "role": "button", "label": "Save changes"}, [{"kind": "click", "action": "Offers", "was": "true"}]
    state = {"actions": [{"kind": "click", "role": "button", "label": "Cancel"}, save]}
    assert unsaved("Stop the offers", state, ticked) is save
    assert unsaved("Turn the offers off but do not save", state, ticked) is None
    assert unsaved("Stop the offers", state, [*ticked, {"kind": "click", "action": "Save changes"}]) is None
    assert unsaved("Stop the offers", {"actions": [save, save]}, ticked) is None and unsaved("Stop", state, []) is None


def test_a_toss_up_between_like_buttons_is_no_move():
    def b(label, role="button"):
        return {"kind": "click", "role": role, "label": label}
    right, bottom = b("middle right: empty"), b("bottom right: empty")
    assert agent.guesses(right, [(right, 0.31), (bottom, 0.26)])
    assert not agent.guesses(right, [(right, 0.62), (bottom, 0.3)])
    assert not agent.guesses(right, [(right, 0.35), (bottom, 0.1)])
    a, c = b("Refuse Advertising Cookies"), b("Refuse Functional Cookies")
    assert not agent.guesses(a, [(a, 0.3), (c, 0.26)])
    a, c = b("Top right", "link"), b("Bottom right", "link")
    assert not agent.guesses(a, [(a, 0.3), (c, 0.26)])


def test_a_click_in_a_search_box_becomes_typing(monkeypatch):
    import asyncio

    did = []

    class Tab:
        url = "https://x.test/"

        async def title(self):
            return "t"

    class Session:
        direct, closed, last_diff = False, False, ""

        async def observe(self, page, after=None, menus=False):
            box = {"node": 1, "role": "searchbox", "value": ""}
            return {"url": "https://x.test/", "title": "t", "text": "x", "marker": str(len(did)), "actions": [
                {**box, "id": "f1", "kind": "fill", "label": "Search"}, {**box, "id": "c1", "kind": "click", "label": "Open Search"}]}

        async def act(self, page, state, action, text=None):
            did.append((action["kind"], text))

        async def fresh(self, page, state, action=None):
            return True

        def is_gone(self, page):
            return False

        async def settled_markdown(self, page):
            return "x"

        async def lists(self, page):
            return []

    async def choose(state, goal, history):
        base = {"confidence": 0.3, "alternatives": [], "usage": {}, "latency_ms": 1, "clicks": []}
        if history:
            return {**base, "action": {"kind": "done", "label": "DONE"}, "operation": "DONE", "probability": 1}
        return {**base, "action": state["actions"][1], "operation": "CLICK", "probability": 0.6}

    async def text(context):
        return "lamps", {"latency_ms": 1, "usage": {}}

    async def met(*a, **k):
        return True, {}, 0

    async def rank(goal, blocks):
        return [], {}

    for name, fake in (("choose", choose), ("field_text", text), ("goal_met", met), ("rank_blocks", rank)):
        monkeypatch.setattr(agent, name, fake)
    asyncio.run(agent.run(Session(), "Search for lamps", page=Tab()))
    assert did == [("fill", "lamps")]
