"""A replay acts on what the goal names or not at all, `confirm` asks before what can't be taken back, and says about
what. Found on 2026-12-24: a saved "Cancel order #1042" cancelled #1043 once #1042 was gone, "Remove Pieter Jansen"
removed Anna Bos after someone joined the team, and both ended done. Real pages in Playwright's Chromium, where the
labels and rows come from; the decision model is a script."""

import asyncio
import json

import pytest

from clearcote_jet import agent, mcp_server
from clearcote_jet.browser import Session
from clearcote_jet.describe import irreversible, needs_asking, pending_step, same_control, why_asked
from clearcote_jet.skills import SkillStore, _Walk, locate, picked_by_rank, replay, run_with_skill, skill_from_run
from clearcote_jet.slots import Values

from test_sync import no_model

HOME = "https://site.example/"
TEAM = ["Anna Bos", "Pieter Jansen", "Sara Vos"]


def team(names):
    rows = "".join(f"<tr><td>{i}</td><td>{n}</td><td>{n.split()[0].lower()}@site.example</td><td>Editor</td><td>"
                   f"<button onclick=\"done('{n}')\">Remove</button></td></tr>" for i, n in enumerate(names, 1))
    return f"<h1>Team</h1><table>{rows}</table>"


def orders(numbers):
    return "<h1>Orders</h1>" + "".join(f"<p>Order {n} <button onclick=\"done('{n}')\">Cancel order #{n}</button></p>"
                                       for n in numbers)


def news(titles):
    return "<h1>News</h1><ul>" + "".join(f"<li><a href='#' onclick=\"done('{t}')\">{t}</a></li>" for t in titles) + "</ul>"


def switch(on, attr="role=switch aria-checked"):
    name = attr.split()[-1]
    return (f"<h1>Settings</h1><p id=s>{'On' if on else 'Off'}</p><button {attr}={str(on).lower()} onclick=\""
            f"const v=this.getAttribute('{name}')!='true';this.setAttribute('{name}',v);"
            "document.getElementById('s').textContent=v?'On':'Off';did.push(v)\">Weekly email</button>")


class Site:
    """One page whose body the test changes between two runs; `did` in the page is what really happened."""

    def __init__(self, chromium, body):
        self.chromium, self.body = chromium, body

    async def visit(self, work):
        async with self.chromium() as browser:
            context = await browser.new_context(viewport={"width": 1000, "height": 700})

            async def serve(route):
                await route.fulfill(content_type="text/html", body="<!doctype html><title>Site</title><script>window.did=[];"
                                    "const done=x=>{did.push(x);document.body.innerHTML='<h1>That is done</h1>'}</script>" + self.body)
            await context.route("**/*", serve)
            session = Session(context, humanize=False)
            page = await session.new_tab(HOME)
            return await work(session, page), await page.evaluate("did")


def script(monkeypatch, *plan):
    """The model picks the control `plan` names: (label, text its row has), then DONE."""
    left = list(plan)

    async def choose(state, goal, history):
        if not left:
            action, op = {"id": "DONE", "kind": "done", "label": "DONE"}, "DONE"
        else:
            label, row = left.pop(0)
            action = next(a for a in state["actions"] if a["label"] == label and row in (a.get("item") or ""))
            op = "CLICK"
        return {"action": action, "operation": op, "target": None, "probability": 0.9, "confidence": 1.0,
                "alternatives": [], "usage": {"input_tokens": 1}, "latency_ms": 1}

    async def rank_blocks(goal, blocks):
        return [0.9] * len(blocks), {"input_tokens": 1}
    monkeypatch.setattr(agent, "choose", choose)
    monkeypatch.setattr(agent, "rank_blocks", rank_blocks)


def learn_then(monkeypatch, tmp_path, chromium, goal, before, pick, after, values=None, now=None, **replayed):
    """Learn `goal` on `before`, then replay it with no model on `after`. -> (skill, replay's result, what it did)."""
    store, site = SkillStore(tmp_path), Site(chromium, before)
    script(monkeypatch, pick)
    first, _ = asyncio.run(site.visit(lambda s, p: run_with_skill(s, goal, url=HOME, page=p, store=store, values=values)))
    assert first["status"] == "done" and first["skill"]["used"] == "learned", first
    skill = store.get(goal, HOME)
    no_model(monkeypatch)
    site.body = after
    result, did = asyncio.run(site.visit(lambda s, p: replay(s, skill, p, values=Values(now or values), **replayed)))
    return skill, result, did


# --- the right row -------------------------------------------------------------------------------------------------

def test_a_row_that_moved_is_found_again_by_the_name_in_the_goal(monkeypatch, tmp_path, chromium):
    skill, result, did = learn_then(monkeypatch, tmp_path, chromium, "Remove Pieter Jansen from the team.", team(TEAM),
                                    ("Remove", "Pieter"), team(["Ahmed Kaya", *TEAM]))
    assert skill["steps"][0]["item"] == "2 Pieter Jansen pieter@site.example Editor Remove" and skill["steps"][0]["alike"] == 3
    assert did == ["Pieter Jansen"] and result["status"] == "done"


@pytest.mark.parametrize("left", [["Anna Bos", "Sara Vos"], ["Anna Bos"]])
def test_a_row_that_is_gone_is_nobody_else(monkeypatch, tmp_path, chromium, left):
    _, result, did = learn_then(monkeypatch, tmp_path, chromium, "Remove Pieter Jansen from the team.", team(TEAM),
                                ("Remove", "Pieter"), team(left))
    assert did == [] and result["status"] == "diverged"


def test_a_template_finds_the_row_of_this_runs_value(monkeypatch, tmp_path, chromium):
    _, result, did = learn_then(monkeypatch, tmp_path, chromium, "Remove {{who}} from the team.", team(TEAM),
                                ("Remove", "Pieter"), team(TEAM), values={"who": "Pieter Jansen"}, now={"who": "Sara Vos"})
    assert did == ["Sara Vos"] and result["status"] == "done"


def test_a_place_in_a_list_is_not_enough_for_what_cannot_be_taken_back(monkeypatch, tmp_path, chromium):
    _, result, did = learn_then(monkeypatch, tmp_path, chromium, "Remove the second member.", team(TEAM),
                                ("Remove", "Pieter"), team(["Ahmed Kaya", *TEAM]))
    assert did == [] and result["status"] == "diverged"


def test_another_order_is_not_cancelled_when_the_named_one_is_gone(monkeypatch, tmp_path, chromium):
    goal, pick = "Cancel order #1042.", ("Cancel order #1042", "")
    _, result, did = learn_then(monkeypatch, tmp_path, chromium, goal, orders([1041, 1042, 1043]), pick, orders([1041, 1043]))
    assert did == [] and result["status"] == "diverged"
    _, result, did = learn_then(monkeypatch, tmp_path / "b", chromium, goal, orders([1041, 1042]), pick, orders([1040, 1041, 1042]))
    assert did == ["1042"] and result["status"] == "done"


def test_a_number_the_goal_names_is_no_counter():
    offers = [{"kind": "click", "role": "link", "label": "Invoice 2293", "node": 1}]
    step = {"kind": "click", "role": "link", "label": "Invoice 2291", "nth": 0, "nth_shape": 0, "alike": 1}
    assert locate(step, offers, "Open invoice 2291") is None
    assert locate(step, offers, "Open my invoice")["node"] == 1  # a label with a count in it still changes
    assert locate({**step, "label": "Delete invoice 2291"}, [{**offers[0], "label": "Delete invoice 2293"}], "Clean up") is None


def test_a_step_learned_before_this_is_learned_again_and_one_written_by_hand_is_not():
    offers = [{"kind": "click", "role": "button", "label": "Remove", "node": n} for n in (1, 2)]
    old = {"kind": "click", "role": "button", "label": "Remove", "nth": 1}
    assert locate(old, offers) is None and locate(old, offers, edited=True)["node"] == 2
    assert locate({**old, "label": "Open"}, [{**a, "label": "Open"} for a in offers])["node"] == 2


# --- on stays on, and the newest is the newest -----------------------------------------------------------------------

@pytest.mark.parametrize("attr", ["role=switch aria-checked", "aria-pressed"])
def test_a_switch_already_on_is_left_on(monkeypatch, tmp_path, chromium, attr):
    goal, pick = "Turn on the weekly email.", ("Weekly email", "")
    _, result, did = learn_then(monkeypatch, tmp_path, chromium, goal, switch(False, attr), pick, switch(True, attr))
    assert did == [] and result["status"] == "done"
    _, result, did = learn_then(monkeypatch, tmp_path / "b", chromium, goal, switch(False, attr), pick, switch(False, attr))
    assert did == [True] and result["status"] == "done"
    _, _, did = learn_then(monkeypatch, tmp_path / "c", chromium, "Toggle the weekly email.", switch(False, attr), pick,
                           switch(True, attr))
    assert did == [False]


def test_the_newest_is_chosen_again(monkeypatch, tmp_path, chromium):
    _, result, did = learn_then(monkeypatch, tmp_path, chromium, "Open the newest article.", news(["Bridge opens", "First snow"]),
                                ("Bridge opens", ""), news(["Second ferry", "Bridge opens", "First snow"]))
    assert did == [] and result["status"] == "diverged" and "chosen again" in result["detail"]


def test_what_a_ranked_goal_names_is_replayed():
    link = {"kind": "click", "role": "link", "label": "Laptops"}
    assert not picked_by_rank(link, "Open the cheapest laptop")
    assert picked_by_rank({**link, "label": "Kite Air"}, "Open the cheapest laptop")
    assert picked_by_rank({**link, "label": "Laptop Nova 14"}, "Open the cheapest laptop")
    assert not picked_by_rank({**link, "label": "Kite Air"}, "Open the Kite Air")
    assert not picked_by_rank({**link, "role": "button", "label": "Search"}, "Find the newest article on ferries")
    assert picked_by_rank({**link, "role": "button", "label": "Add to cart", "alike": 4, "item": "Blue mug"}, "Add the cheapest mug")
    assert not picked_by_rank({**link, "label": "Continue"}, "Fill in first name Ann and last name Bos")


# --- confirm: what is asked about --------------------------------------------------------------------------------------

@pytest.mark.parametrize("label", [
    "Cancel subscription", "Close my account", "Accept offer", "Withdraw application", "Apply now", "Yes, delete it", "Finish",
    "Verstuur", "Verwijder", "Opzeggen", "Zahlungspflichtig bestellen", "Kündigen", "Résilier", "Realizar pedido", "Conferma",
    "Finalizar compra", "Usuń", "Satın al", "Удалить", "حذف", "注文を確定する", "删除", "결제하기", "Order now", "Delete order history",
    "Empty trash", "Request withdrawal", "Unpublish", "Abonnement stopzetten", "Passer la commande", "Tramitar pedido"])
def test_these_cannot_be_taken_back(label):
    assert irreversible({"kind": "click", "label": label})


@pytest.mark.parametrize("label", [
    "Cancel", "Close", "Accept all cookies", "Yes, I agree", "Apply", "Apply filters", "Reset filters", "Remove filter", "Sign in",
    "Order history", "View order", "Track my order", "Book reviews", "Payment methods", "Te koop", "注文履歴", "Next", "Back to orders"])
def test_these_can(label):
    assert not irreversible({"kind": "click", "label": label})


def test_a_button_is_named_by_its_text_not_its_value(chromium):
    async def look(session, page):
        return await session.observe(page)
    body = "<form><button name=a value=12>Delete account</button><input type=submit value='Send it'></form>"
    state, _ = asyncio.run(Site(chromium, body).visit(look))
    assert [(a["label"], a["value"]) for a in state["actions"] if a["kind"] == "click"] == [("Delete account", ""), ("Send it", "Send it")]


def test_enter_is_asked_about_except_in_a_search_box():
    enter = {"kind": "key", "key": "Enter", "label": "Press the Enter key"}
    typed = {"kind": "fill", "role": "textbox", "action": "Message", "text": "See you at noon"}
    assert needs_asking(enter, [typed]) and needs_asking(enter, [])
    assert not needs_asking(enter, [{**typed, "role": "searchbox"}]) and not needs_asking({**enter, "key": "Escape"}, [typed])
    assert pending_step(enter, [], [typed]) == {"kind": "key", "label": "Press the Enter key", "role": None,
                                                "item": "Message: See you at noon"}


def test_the_question_says_which_row_and_the_answer_is_about_that_row(monkeypatch, tmp_path, chromium):
    site, asked = Site(chromium, team(TEAM)), []

    async def work(session, page):
        async def approve(pending, detail):
            asked.append((pending["label"], pending["item"], detail))
            # someone else leaves while the person decides: every row moves up
            await page.evaluate("document.querySelector('tr').remove()")
            return True
        return await agent.run(session, "Remove Pieter Jansen", page=page, confirm=True, approve=approve)
    script(monkeypatch, ("Remove", "Pieter"))
    result, did = asyncio.run(site.visit(work))
    assert did == ["Pieter Jansen"] and result["status"] == "done"
    assert asked == [("Remove", "2 Pieter Jansen pieter@site.example Editor Remove", "stopped before 'Remove' ('2 Pieter Jansen "
                      "pieter@site.example Editor Remove'), which can't be taken back: confirm to go ahead")]


def test_a_yes_for_a_row_that_left_is_not_for_the_next():
    rows = [{"kind": "click", "role": "button", "label": "Remove", "node": i, "item": n} for i, n in enumerate(TEAM)]
    asked = pending_step(rows[1], rows)
    assert asked["nth"] == 1 and same_control(asked, rows) is rows[1]
    assert same_control(asked, [rows[0], rows[2]]) is None
    assert "Pieter Jansen" in why_asked(asked)


def test_mcp_names_the_very_control_that_was_asked_about(chromium):
    async def look(session, page):
        view = await session.observe(page)
        third = [a for a in view["actions"] if a["label"] == "Remove"][2]
        fresh = await session.observe(page)
        call = mcp_server._go_ahead(fresh, pending_step(third, view["actions"]), "t1")
        gone = mcp_server._go_ahead(fresh, {**pending_step(third, view["actions"]), "item": "Someone else"}, "t1")
        enter = mcp_server._go_ahead(fresh, {"kind": "key", "label": "Press Enter", "role": None}, "t1")
        return call, gone, enter, any(a["id"] == "key_enter" for a in fresh["actions"])
    out, _ = asyncio.run(Site(chromium, team(TEAM)).visit(look))
    assert out == ("act(tab_id='t1', op='CLICK', target='3')", None, "act(tab_id='t1', op='KEY_ENTER')", True)


# --- Enter in a saved task ----------------------------------------------------------------------------------------------

class Keys:
    def __init__(self):
        self.pressed, self.state = [], {"url": HOME, "text": "", "actions": [], "marker": "1"}

    async def observe(self, page, **_):
        return self.state

    async def act(self, page, state, action, text=None):
        self.pressed.append(action["key"])


@pytest.mark.parametrize("key", ["Enter", None])  # None: as saved before the key was noted
def test_a_learned_enter_is_pressed_again_and_asked_about(key):
    trace = [{"kind": "key", "action": "Press the Enter key (in the field or page that has focus)", "role": None,
              "target": {"nth": 0, "nth_shape": 0, **({"key": key} if key else {})}}]
    steps = skill_from_run("say hi", HOME, {"status": "done", "learned": {"end": {}}, "trace": trace})["steps"]
    page = type("Page", (), {"url": HOME})()

    def go(confirm):
        keys = Keys()
        walk = _Walk(keys, page, Values(), confirm, None, None, [], lambda: 0)
        walk.state = keys.state
        return asyncio.run(walk.steps(json.loads(json.dumps(steps)), steps, ""))[0], keys.pressed
    assert go(False) == ("done", ["Enter"])
    assert go(True) == ("needs_confirmation", [])
