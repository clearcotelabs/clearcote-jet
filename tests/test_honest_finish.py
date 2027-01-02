"""A finish that is checked, a stop that says why, an answer in the page's own words, and the key it is asked with."""

import asyncio

import pytest

from clearcote_jet import agent, model
from clearcote_jet.describe import unclear, unsaved
from test_agent import FIELD, Page, Session, decision, script

CALC = {"id": "e9", "node": 9, "kind": "click", "role": "button", "label": "Work it out", "value": ""}
SEND = {**CALC, "label": "Send request"}


def asked(monkeypatch, **answers):
    """The yes/no questions answered from `answers` (0 where not given). -> the names asked, in order."""
    seen = []

    async def yes_no(state, **questions):
        seen.extend(questions)
        return {k: answers.get(k, 0) for k in questions}, {"input_tokens": 10}, 1
    monkeypatch.setattr(model, "yes_no", yes_no)
    return seen


def no_quote(monkeypatch, found=None):
    async def quote_for(goal, blocks):
        return found, {"input_tokens": 10}, 1
    monkeypatch.setattr(agent, "quote_for", quote_for)


def go(session, goal="Work out the sum for A-4417", **kw):
    return asyncio.run(agent.run(session, goal, page=Page(), **kw))


def left(monkeypatch, p, button=None):
    """model.unfinished answering p and that button. -> the `unchanged` of each call"""
    seen = []

    async def unfinished(goal, history, page, unchanged):
        seen.append(unchanged)
        return p, button, {"input_tokens": 10}, 1
    monkeypatch.setattr(agent, "unfinished", unfinished)
    return seen


def test_done_with_a_value_not_sent_presses_the_button(monkeypatch):
    no_quote(monkeypatch)
    seen = left(monkeypatch, 0.9, CALC)
    script(monkeypatch, decision("TYPE_TEXT", FIELD), decision("DONE"))
    session = Session()
    r = go(session)
    assert [k for k, _ in session.acts] == ["fill", "click"] and (r["status"], r["reason"]) == ("done", None)
    assert len(seen) == 1 and r["decisions"] == 3


def test_a_button_that_cannot_be_taken_back_is_left_to_the_model(monkeypatch):
    no_quote(monkeypatch, {"text": "x", "probability": 0.9})
    left(monkeypatch, 0.9, {**CALC, "label": "Place order"})
    script(monkeypatch, decision("TYPE_TEXT", FIELD), decision("DONE"))
    session = Session()
    r = go(session)
    assert [k for k, _ in session.acts] == ["fill"] and (r["status"], r["reason"], r["quote"]) == ("done", "unsure", None)


def test_a_doubt_that_was_acted_on_is_gone(monkeypatch):
    no_quote(monkeypatch)
    left(monkeypatch, 0.9)
    script(monkeypatch, decision("TYPE_TEXT", FIELD), decision("DONE"), decision("CLICK", CALC), decision("DONE"))
    r = go(Session())
    assert r["status"] == "done" and r["reason"] is None


def test_done_after_a_press_is_not_asked_about(monkeypatch):
    no_quote(monkeypatch)
    seen = left(monkeypatch, 0.9, CALC)
    script(monkeypatch, decision("TYPE_TEXT", FIELD), decision("CLICK", SEND), decision("DONE"))
    session = Session()
    assert go(session)["status"] == "done" and seen == [] and len(session.acts) == 2


def test_an_unlikely_gap_leaves_done(monkeypatch):
    no_quote(monkeypatch)
    left(monkeypatch, 0.2, CALC)
    script(monkeypatch, decision("TYPE_TEXT", FIELD), decision("DONE"))
    session = Session()
    assert go(session)["reason"] is None and [k for k, _ in session.acts] == ["fill"]


@pytest.mark.parametrize("still,unchanged", [(True, True), (False, False)])
def test_the_model_is_told_whether_the_page_changed(monkeypatch, still, unchanged):
    no_quote(monkeypatch)
    seen = left(monkeypatch, 0.1)
    script(monkeypatch, decision("TYPE_TEXT", FIELD), decision("DONE"))
    session = Session()
    if still:
        look = session.observe

        async def observe(page, after=None, menus=False):
            return {**await look(page, after, menus), "text": "Your sum: 12" + ("\nA-4417" if after else "")}  # the typed value does not count
        session.observe = observe
    go(session)
    assert seen == [unchanged]


def test_the_page_is_compared_with_how_it_was_before_the_first_value(monkeypatch):
    """A tick after a typed value does not start the comparison again: the page changed since the typing."""
    no_quote(monkeypatch)
    seen = left(monkeypatch, 0.1)
    tick = {"id": "e5", "node": 5, "kind": "click", "role": "checkbox", "label": "Express", "value": "", "checked": "false"}
    script(monkeypatch, decision("TYPE_TEXT", FIELD), decision("CLICK", tick), decision("DONE"))
    session, texts = Session(), iter(["Total 1", "Total 2"])
    look, shown = session.observe, {}

    async def observe(page, after=None, menus=False):
        if after or not shown:
            shown["text"] = next(texts, "Total 2")
        return {**await look(page, after, menus), "text": shown["text"]}
    session.observe = observe
    go(session)
    assert seen == [False]


def test_a_failed_question_leaves_done_as_it_was(monkeypatch):
    no_quote(monkeypatch)

    async def broken(state, **questions):
        raise RuntimeError("down")
    monkeypatch.setattr(model, "yes_no", broken)
    script(monkeypatch, decision("TYPE_TEXT", FIELD), decision("DONE"))
    assert go(Session())["status"] == "done"


@pytest.mark.parametrize("answers,reason", [({"needs_login": 0.9, "page_error": 0.2}, "needs_login"), ({"bot_check": 0.8}, "bot_check"),
                                            ({"page_error": 0.75}, "page_error"), ({"needs_login": 0.5}, "no_way_on")])
def test_a_stop_says_why(monkeypatch, answers, reason):
    asked(monkeypatch, **answers)
    script(monkeypatch, decision("BLOCKED"))
    r = go(Session())
    assert r["status"] == "blocked" and r["reason"] == reason and r["quote"] is None


def test_the_answer_is_quoted_with_its_page(monkeypatch):
    no_quote(monkeypatch, {"text": "Body text of section number 2 goes here.", "probability": 0.9})
    script(monkeypatch, decision("DONE"))
    r = go(Session())
    assert r["quote"] == {"text": "Body text of section number 2 goes here.", "probability": 0.9, "url": Page.url}


@pytest.mark.parametrize("choice,p,text", [("q2", 0.9, "Christmas Day is on 25 December."), ("NONE", 0.9, None), ("q2", 0.3, None)])
def test_a_quote_is_a_line_of_the_page_or_nothing(monkeypatch, choice, p, text):
    async def post(url, key, body):
        ids = list(body["questions"]["quote"]["criteria"])
        return {"answers": {"quote": {"choice": choice, "confidence": p, "probabilities": {
            i: p if i == choice else (1 - p) / (len(ids) - 1) for i in ids}}}, "usage": {}}
    monkeypatch.setattr(model, "post_json", post)
    monkeypatch.setattr(model, "decide_key", lambda: "k")
    # with p=0.3 the others must not be likelier: many lines share the rest
    filler = "\n".join(f"- line {i}" for i in range(9))
    found, _, _ = asyncio.run(model.quote_for("When?", ["## Holidays\n\n**Christmas Day** is on 25 December.\n\n" + filler]))
    assert (found and found["text"]) == text


def test_quote_lines_are_cut_from_the_page():
    lines = model.quote_lines(["# Title\n\n- [Christmas](https://x.test) is a day\n\n- [Menu](https://x.test/m)\n\n| a_b | 5 * 3 |", "# Title"])
    assert lines == ["Title", "Christmas is a day", "a_b | 5 * 3"]


@pytest.mark.parametrize("role,label,ask", [("button", "Proceed", True), ("link", "Continue to the next step", True), ("button", "Yes", True),
                                            ("button", "Vote", True), ("link", "Pricing", False), ("button", "Show more", False),
                                            ("button", "Place order", False), ("checkbox", "OK with cookies", False)])
def test_which_clicks_the_model_is_asked_about(role, label, ask):
    assert unclear({"kind": "click", "role": role, "label": label}) is ask


@pytest.mark.parametrize("final,status,clicked", [(0.9, "needs_confirmation", 0), (0.1, "done", 1)])
def test_confirm_stops_before_a_final_click_whatever_its_name(monkeypatch, final, status, clicked):
    no_quote(monkeypatch)
    asked(monkeypatch, final=final)
    proceed = {**CALC, "label": "Proceed"}
    script(monkeypatch, decision("CLICK", proceed), decision("DONE"))
    session = Session()
    r = go(session, confirm=True)
    assert r["status"] == status and len(session.acts) == clicked
    if clicked == 0:
        assert r["pending"]["label"] == "Proceed"


def test_confirm_asks_the_person_when_the_model_does_not_answer(monkeypatch):
    async def broken(state, **questions):
        raise RuntimeError("down")
    monkeypatch.setattr(model, "yes_no", broken)
    script(monkeypatch, decision("CLICK", {**CALC, "label": "Proceed"}))
    session = Session()
    assert go(session, confirm=True)["status"] == "needs_confirmation" and session.acts == []


def test_without_confirm_nothing_is_asked_about_a_click(monkeypatch):
    no_quote(monkeypatch)
    seen = asked(monkeypatch, final=0.9)
    script(monkeypatch, decision("CLICK", {**CALC, "label": "Proceed"}), decision("DONE"))
    assert go(Session())["status"] == "done" and "final" not in seen


@pytest.mark.parametrize("answer", [{}, {"noul": True}, {"noul": 2}, {"noul": "1"}, {"noul": float("nan")}])
def test_an_answer_that_is_no_probability_is_refused(monkeypatch, answer):
    async def post(url, key, body):
        return {"answers": {"a": answer}}
    monkeypatch.setattr(model, "post_json", post)
    monkeypatch.setattr(model, "decide_key", lambda: "k")
    with pytest.raises(ValueError):
        asyncio.run(model.yes_no({}, a="Is it?"))


@pytest.mark.parametrize("env,url,name,key", [
    ({"TYPESAFE_API_KEY": "t", "OPENROUTER_API_KEY": "o"}, model.DECIDE_URL, "jev-latest", "t"),
    ({"OPENROUTER_API_KEY": "o"}, model.OPENROUTER_URL, "~typesafe/jev-latest", "o"),
    ({"OPENROUTER_API_KEY": "o", "TYPESAFE_MODEL": "jev-1.16"}, model.OPENROUTER_URL, "typesafe/jev-1.16", "o")])
def test_which_account_the_decision_model_is_reached_with(monkeypatch, env, url, name, key):
    for k in ("TYPESAFE_API_KEY", "OPENROUTER_API_KEY", "TYPESAFE_MODEL"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert (model.decide_url(), model.decide_model(), model.decide_key()) == (url, name, key)


@pytest.mark.parametrize("p,stop,left", [(0.9, 0.1, 0.9), (0.9, 0.4, 0), (0.2, 0.1, 0.2)])
def test_a_goal_that_says_stop_is_left_alone(monkeypatch, p, stop, left):
    async def post(url, key, body):
        assert body["state"]["since_then"].startswith("The text of `page` is exactly") and body["state"]["buttons"] == ["Work it out"]
        return {"answers": {"left": {"noul": p}, "stop": {"noul": stop}, "press": {"choice": "b1", "confidence": 1, "probabilities": {"NONE": 0, "b1": 1}}}}
    monkeypatch.setattr(model, "post_json", post)
    monkeypatch.setattr(model, "decide_key", lambda: "k")
    got = asyncio.run(model.unfinished("Add them up", [], {"url": "u", "title": "t", "text": "Sum: 3", "actions": [CALC, FIELD]}, True))
    assert got[:2] == (left, CALC)


@pytest.mark.parametrize("goal,saves", [("Fill in the reason late train and save", True), ("Fill in the reason late train, I will check it and save it myself", False),
                                        ("Vul de reden in, ik sla het zelf op", False), ("Turn on alerts and save", True)])
def test_what_the_person_saves_themselves_is_left(goal, saves):
    save = {**CALC, "label": "Save"}
    found = unsaved(goal, {"actions": [save], "url": "u"}, [{"kind": "fill", "action": "Reason", "text": "x", "url": "u"}])
    assert found == (save if saves else None)
