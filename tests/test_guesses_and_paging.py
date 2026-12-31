"""A stuck run's guess only looks, never changes something; and a pager screens away is reached with Page Down. Through the
real snapshot.js in Playwright's own Chromium: no Clearcote, no network, no model calls."""

import asyncio

import pytest

from clearcote_jet import agent
from clearcote_jet.browser import Session
from clearcote_jet.describe import only_looks

PAGE = """<!doctype html><title>Guess</title>
<form method=post action="/move"><button name=square value=9>bottom right: empty</button></form>
<form onsubmit="return false"><input name=note><button>Done here</button></form>
<form role=search><input name=term><button>Go</button></form>
<form><input name=q><button>Find it</button></form>
<a href="/invoice.pdf" download>Invoice 2</a><a href="/more">Add-ons guide</a>
<label><input type=checkbox> Weekly mail</label><button type=button role=switch aria-checked=true>Alerts</button>
<button type=button>Row actions</button><button type=button>Save draft</button><button type=button>Pay now</button>"""


async def on_page(chromium, html, work):
    async with chromium() as browser:
        session = Session(await browser.new_context(viewport={"width": 1000, "height": 700}), humanize=False)
        page = await session.new_tab()
        await page.set_content(html)
        return await work(session, page)


def test_only_clicks_that_look_can_be_guessed(chromium):
    async def work(session, page):
        clicks = [a for a in (await session.observe(page))["actions"] if a["kind"] == "click" and "node" in a]
        return {a["label"]: only_looks(a) for a in clicks if not a["label"].startswith("Open ")}
    assert asyncio.run(on_page(chromium, PAGE, work)) == {
        "bottom right: empty": False, "Done here": False, "Go": False, "Find it": True, "Invoice 2": False,
        "Add-ons guide": True, "Weekly mail": False, "Alerts": False, "Row actions": True, "Save draft": False,
        "Pay now": False}


def test_a_stuck_run_skips_a_deed_and_guesses_the_next_click(monkeypatch):
    from test_stuck_fixes import Session as Scripted, state
    move = {"id": "e1", "node": 1, "kind": "click", "role": "button", "label": "bottom right: empty", "deed": True}
    menu = {"id": "e2", "node": 2, "kind": "click", "role": "button", "label": "Row actions"}

    def run(offered):
        async def choose(state, goal, history):
            return {"action": {"kind": "blocked", "label": "BLOCKED"}, "operation": "BLOCKED", "probability": 0.8,
                    "confidence": 1, "alternatives": [], "usage": {}, "latency_ms": 1,
                    "fallback": [{"action": a, "probability": 0.15} for a in offered]}
        monkeypatch.setattr(agent, "choose", choose)
        session = Scripted([state("Board", offered)])
        result = asyncio.run(agent.run(session, "Win the game", url="https://x.test/"))
        return [a[1] for a in session.acted], result["status"]
    assert run([move]) == ([], "blocked")
    assert run([move, menu]) == (["Row actions"], "blocked")


LIST = """<!doctype html><title>List</title><input id=f><div style="height:3000px">Books</div>
<ul class=pager><li><a href="#two">next</a></li></ul><div style="height:%spx"></div>
<script>window.hit=0;addEventListener('click',e=>{if(e.target.matches('a'))hit++});addEventListener('keydown',e=>{if(window.eat)e.preventDefault()})</script>"""


@pytest.mark.parametrize("before,uses_keys,below", [("0", True, 300), ("0", True, 4000), ("document.getElementById('f').focus()", False, 300),
                                               ("window.eat=true", False, 300)])
def test_a_pager_screens_away_is_reached_and_clicked(chromium, before, uses_keys, below):
    async def work(session, page):
        await page.evaluate(before)
        state = await session.observe(page)
        pager = next(a for a in state["actions"] if a["label"] == "Pages › next")
        session.humanize = True  # the paging keys belong to the human-paced way
        await session._page_keys_to(page, pager["node"])
        moved = await page.evaluate("scrollY") > 1500
        await page.evaluate("scrollTo(0, 0)")
        await session.act(page, await session.observe(page), pager)
        return moved, await page.evaluate("hit") == 1
    assert asyncio.run(on_page(chromium, LIST.replace("%s", str(below)), work)) == (uses_keys, True)
