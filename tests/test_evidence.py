"""What a run is told, and what it does, so that it finds the thing, does it once and knows that it is done (2026-12-31)."""

import asyncio

import pytest

from clearcote_jet import agent, model, rank
from clearcote_jet.describe import only_looks


def rows(*pairs, title=""):
    return {"title": title, "rows": [{"name": n, "text": t} for n, t in pairs]}


def test_a_list_is_sorted_by_what_the_goal_ranks_by():
    tents = rows(("Alder", "€189"), ("Iris", "€ 89,50"), ("Kelp", "€1.095,00"))
    assert rank.ranking("Open the cheapest tent", [tents])[0].startswith("3 items, lowest price first: Iris (€ 89,50); Alder")
    assert "highest price first: Kelp" in rank.ranking("Open the most expensive tent", [tents])[0]
    dated = rows(("a", "3 November 2026"), ("b", "Dec 19, 2026"), ("c", "2026-09-28"))
    assert "newest first: b" in rank.ranking("Open the most recent invoice", [dated])[0]
    assert "best rating first: y" in rank.ranking("the best rated campsite", [rows(("x", "4.3 stars"), ("y", "4,8 / 5"), ("z", "4.6 stars"))])[0]


@pytest.mark.parametrize("goal,groups", [
    ("Open the first tent", [rows(("a", "€1"), ("b", "€2"), ("c", "€3"))]),  # ranks by nothing
    ("Open the cheapest", [rows(("a", "€1"), ("b", "$2"), ("c", "€3"))]),  # two currencies
    ("Open the cheapest", [rows(("a", "€1"), ("b", "sold out"), ("c", "ask us"), ("d", "€3"), ("e", "€4"))]),  # gaps
    ("The cheapest and the newest", [rows(("a", "€1"), ("b", "€2"), ("c", "€3"))]),  # two rankings
])
def test_no_order_is_given_where_there_is_none(goal, groups):
    assert rank.ranking(goal, groups) is None


@pytest.mark.parametrize("text,value", [("1.299,00", 1299), ("1,299.00", 1299), ("989,50", 989.5), ("1.049", 1049), ("99.5", 99.5)])
def test_prices_are_read_in_both_notations(text, value):
    assert rank.number(text) == value


def test_the_item_clicked_is_found_in_the_list():
    names = ["The Road to Little Dribbling: Adventures", "Elm 1"]
    assert rank.same_item("The Road to Little ...", names) == names[0] and rank.same_item("Elm 1", names) == "Elm 1"
    assert rank.same_item("Travel", names) is None and rank.same_item("Elm", names) is None


def test_names_in_a_goal():
    assert agent.goal_names("Find the book The Salt Road and open it.") == ["The Salt Road"]
    assert agent.goal_names("Open The Salt Road.") == ["The Salt Road"]
    assert agent.goal_names("Cancel order #1042 of 2026.") == ["#1042"]
    assert agent.goal_names("Turn on dark mode.") == []


def test_a_guess_never_presses_what_may_do_something():
    ok = lambda role, label, **k: only_looks({"role": role, "label": label, **k})  # noqa: E731
    assert not ok("button", "middle left: empty") and not ok("button", "Pay") and not ok("link", "Log out")
    assert ok("button", "Row 3 › More") and ok("button", "Release Date ▼") and ok("link", "Pricing")
    assert ok("button", "Filters", expanded="false") and ok("heading", "Create an account", jump=True)


def test_the_screen_is_found_where_most_of_its_lines_are():
    note = "This note is repeated in every section."
    blocks = [f"## Section {i} has a title\n\n{note}" for i in range(20)]
    assert model.screen_anchor(blocks, f"Section 15 has a title\n{note}") == 13


def test_a_number_set_with_plus_and_minus_is_reached_before_saving():
    plus = {"kind": "click", "label": "More guests"}
    state = {"actions": [plus, {"kind": "click", "label": "Save"}]}
    counter = agent._counted("Guests 4 Save", "Guests 5 Save", plus)
    assert counter == ("More guests", 4, 5)
    done = [{"action": "More guests"}]
    assert agent._short_of_number("Set the guests to 6 and save", counter, done, state) == plus
    assert agent._short_of_number("Set the guests to 5 and save", counter, done, state) is None
    assert agent._short_of_number("Set 2 rooms and 6 guests", counter, done, state) is None  # which number is not clear
    assert agent._counted("Likes 4", "Likes 5", {"kind": "click", "label": "Like"}) is None


def test_controls_with_the_same_label_name_their_row():
    acts = [{"id": f"e{i}", "node": i, "kind": "click", "role": "button", "label": "Delete", "item": f"{who} Delete"}
            for i, who in enumerate(("Anna", "PromoBot"), 1)]
    page = {"url": "u", "title": "t", "text": "", "actions": [*acts, {"id": "e3", "node": 3, "kind": "click", "role": "button",
            "label": "Bookmark", "pressed": "false", "item": "x"}]}
    view, _, _ = model.page_view(page, [])
    assert view["elements"] == ['[1] button "Delete" row="Anna Delete"', '[2] button "Delete" row="PromoBot Delete"',
                                '[3] button "Bookmark" pressed=false']


@pytest.mark.parametrize("p,met", [(0.95, True), (0.6, False)])
def test_a_blocked_run_is_done_only_when_the_answer_is_sure(monkeypatch, p, met):
    async def post(url, key, body):
        assert body["state"]["sorted_list"] == "Iris first"
        return {"answers": {"met": {"choice": "MET", "probabilities": {"MET": p, "NOT_MET": 1 - p}, "confidence": p}}, "usage": {}}
    monkeypatch.setattr(model, "post_json", post)
    monkeypatch.setattr(model, "decide_key", lambda: "k")
    got, _, _ = asyncio.run(model.goal_met("Open it", [{"action": "Open", "kind": "click"}], {"url": "u", "title": "t", "text": "x", "ranking": "Iris first"}))
    assert got is met


def test_a_count_ranks_and_the_heading_picks_the_list():
    books = rows(("Emma (12)", ""), ("Dracula (1,250)", ""), ("Ulysses (90)", ""), title="Top 100 EBooks yesterday")
    people = rows(("Austen (99)", ""), ("Joyce (98)", ""), ("Stoker (97)", ""), title="Top 100 Authors yesterday")
    month = rows(("Emma (9000)", ""), ("Dracula (8000)", ""), ("Ulysses (7000)", ""), title="Top 100 EBooks last 30 days")
    line, names = rank.ranking("Open the book that was downloaded most yesterday.", [people, month, books])
    assert names[0] == "Dracula (1,250)" and line.startswith("'Top 100 EBooks yesterday', 3 items, highest number first")
    assert rank.ranks_by("a tent cheaper than €300") is None


def test_pages_opened_one_by_one_are_compared():
    seen = {"/oak": ("Oak desk", rank.value("price", "€349")), "/pine": ("Pine desk", rank.value("price", "€289"))}
    line, best = rank.opened("put the cheaper one in the cart", seen)
    assert best == "/pine" and line == "lowest price first: Pine desk (€289); Oak desk (€349)"
    assert rank.opened("put the more expensive one in the cart", seen)[1] == "/oak"
    assert rank.opened("put one in the cart", seen) is None and rank.opened("the cheaper one", {"/oak": seen["/oak"]}) is None


def test_a_long_goal_is_split_and_a_short_one_is_not():
    from clearcote_jet.model import goal_parts, goal_spans
    goal = ("Please send a request for our event. The contact name is Marieke van den Heuvel and the company is Noordzee "
            "Advies. We are based at Lange Voorhout 58 in Den Haag. For catering wishes put vegetarian lunch without nuts, "
            "and for parking put six spaces near entrance. Only then send it, please do not leave anything empty at all.")
    parts = goal_parts(goal)
    assert any("Marieke van den Heuvel" in goal_spans(p, 9) for p in parts)
    assert any("vegetarian lunch without nuts" in goal_spans(p, 9) for p in parts)
    assert goal_parts("Type Marieke in the name field.") == []


def test_controls_past_the_limit_are_offered_when_the_goal_names_them():
    from clearcote_jet.agent import _with_named
    b = lambda i, label: {"id": f"e{i}", "node": i, "kind": "click", "role": "button", "label": label}  # noqa: E731
    state = {"actions": [b(1, "t1"), b(2, "t2"), {"id": "scroll", "kind": "scroll", "label": "Scroll"}],
             "rest": [b(3, "t3"), b(4, "Publish report")]}
    got = _with_named(state, "Click Publish report.")
    assert [a["label"] for a in got["actions"]] == ["t1", "Publish report", "Scroll"] and "rest" not in got
    assert got["actions"][1]["id"] == "e2" and len(_with_named(state, "Click it")["actions"]) == 3


def test_a_gesture_is_never_a_guess():
    drag = {"kind": "select", "role": "draggable", "drag": True, "label": "Drag › A → Done", "node": 1}
    turn = {"kind": "click", "role": "item", "gesture": "dblclick", "label": "Double-click › notes.txt", "node": 2}
    assert not only_looks(drag) and not only_looks(turn)


def test_dropping_on_a_bin_asks_first():
    from clearcote_jet.describe import needs_asking
    drag = lambda to: {"kind": "select", "drag": True, "label": f"Drag › Delete old files → {to}", "node": 1}  # noqa: E731
    assert needs_asking(drag("Trash"), []) and not needs_asking(drag("Done"), [])
