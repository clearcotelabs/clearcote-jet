"""The second look before DONE is believed, and the pace of the mouse."""
import asyncio

import pytest

from clearcote_jet import browser, model


@pytest.mark.parametrize("met, reached, not_reached, neighbour, kind, fine, doubt", [
    (0.9, 0.95, 0.05, 0.1, 0.1, True, False),   # both ways round agree
    (0.9, 0.2, 0.8, 0.1, 0.1, False, True),     # the steps look right, the page does not show it
    (0.9, 0.55, 0.6, 0.3, 0.1, True, False),    # no clear answer: DONE stands
    (0.3, 0.8, 0.2, 0.1, 0.1, False, False),    # a step is missing
    (0.9, 0.86, 0.18, 0.86, 0.1, False, True),  # it reads as done, but is next door: search results for the page asked for
    (0.9, 0.9, 0.1, 0.1, 0.8, False, True),  # the right subject, but a news story about it
])
def test_a_page_is_asked_about_both_ways_round(monkeypatch, met, reached, not_reached, neighbour, kind, fine, doubt):
    async def post(url, key, body):
        assert set(body["questions"]) == {"met", "reached", "not_reached", "neighbour", "kind"}  # one request
        return {"answers": {"met": {"choice": "MET", "probabilities": {"MET": met, "NOT_MET": 1 - met}},
                            "reached": {"noul": reached}, "not_reached": {"noul": not_reached}, "neighbour": {"noul": neighbour}, "kind": {"noul": kind}}, "usage": {}}

    monkeypatch.setattr(model, "post_json", post)
    monkeypatch.setattr(model, "decide_key", lambda: "k")
    monkeypatch.setattr(model, "validate_choice", lambda answer, _: answer)
    ok, said, _, _ = asyncio.run(model.second_look("Open it", [], {"url": "u", "title": "t", "text": "x"}))
    assert (ok, said["doubt"]) == (fine, doubt)


def test_the_pace_is_only_set_where_none_was_asked_for():
    assert browser.pace(False) is False and browser.pace({"preset": "careful"}) == {"preset": "careful"}
    assert browser.pace(True) in (True, {"preset": "quick"}, {"preset": "quick", "attention": False})


def test_what_is_ticked_or_filled_in_is_shown():
    tick = {"id": "a", "kind": "click", "node": 1, "role": "checkbox", "label": "Done", "item": "Water plants", "checked": True}
    name = {"id": "b", "kind": "fill", "node": 2, "role": "textbox", "label": "Name", "value": "Ann"}
    link = {"id": "c", "kind": "click", "node": 3, "role": "link", "label": "Home"}
    lines = model.in_state({"actions": [tick, name, link]})
    assert len(lines) == 2 and "checked=True" in lines[0] and 'value="Ann"' in lines[1]
    assert model.in_state({}) == []


@pytest.mark.parametrize("p, short, worked, double", [
    (0.9, 0.1, 0.9, True), (0.3, 0.1, 0.9, False),
    (0.9, 0.9, 0.9, False),  # three mugs, one so far
    (0.9, 0.1, 0.1, False),  # "Please choose a size"
])
def test_pressing_the_same_button_again_is_asked_about(monkeypatch, p, short, worked, double):
    async def yes_no(state, **questions):
        assert state["button"] == "Add to cart" and set(questions) == {"twice", "short", "worked"}
        return {"twice": p, "short": short, "worked": worked}, {}, 0

    monkeypatch.setattr(model, "yes_no", yes_no)
    page = {"url": "u", "title": "t", "text": "Added to your cart"}
    assert asyncio.run(model.twice("Put it in the cart", [], page, "Add to cart"))[0] is double


def test_add_to_cart_is_not_a_button_to_press_again_and_again():
    from clearcote_jet.agent import stepper
    assert all(stepper(x) for x in ("+", "Add guest", "More", "Increase")) and not stepper("Add to cart") and not stepper("Save")


@pytest.mark.parametrize("confirm, left, did", [(0.93, 0.2, True), (0.7, 0.8, False), (0.1, 0.1, False)])
def test_a_stuck_end_can_be_a_finished_job(monkeypatch, confirm, left, did):
    async def yes_no(state, **questions):
        assert set(questions) == {"confirm", "left"}
        return {"confirm": confirm, "left": left}, {}, 0

    monkeypatch.setattr(model, "yes_no", yes_no)
    page = {"url": "u", "title": "t", "text": "Added to your cart"}
    assert asyncio.run(model.finished("Put the dearest lamp in the cart", [], page))[0] is did
