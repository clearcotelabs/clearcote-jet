"""Before a run ends on a page, that page is weighed against the links passed over that are named like the goal."""

import asyncio

from clearcote_jet import agent
from clearcote_jet.agent import same_site
from clearcote_jet.describe import named_alike

HOME, FUNCTIONS, GENERICS = "https://x.test/", "https://x.test/functions", "https://x.test/generics"


def test_links_named_like_the_goal_come_first():
    links = [{"label": n} for n in ("More on Functions: Generic Functions", "Generics", "Blog", "Open the handbook")]
    assert [k["label"] for k in named_alike("Open the handbook chapter on generics.", links)][0] == "Generics"
    assert named_alike("Open the page about cats", [{"label": "Dogs"}, {"label": "Open page"}]) == []
    assert named_alike("Open the page that explains ConfigMaps", [{"label": "ConfigMap"}])


def test_only_links_of_the_same_site():
    assert same_site("https://docs.x.test/a", "https://www.x.test/") and not same_site("https://y.test/", "https://x.test/")
    assert not same_site("", "")


class Site:
    direct, closed, last_diff = False, False, ""

    def __init__(self):
        self.url, self.visits = HOME, []

    def is_gone(self, page):
        return False

    async def observe(self, page, after=None, menus=False):
        actions = [{"id": "e1", "node": 1, "kind": "click", "role": "link", "label": "Functions"}] if self.url == HOME else []
        return {"url": self.url, "title": self.url, "text": self.url, "marker": self.url, "scroll": {}, "actions": actions}

    async def links(self, page):
        return [{"label": "Functions", "url": FUNCTIONS}, {"label": "Generics", "url": GENERICS},
                {"label": "Generics", "url": "https://elsewhere.test/generics"}] if self.url == HOME else []

    async def act(self, page, state, action, text=None):
        await self.goto(page, FUNCTIONS)

    async def goto(self, page, url):
        self.url = page.url = url
        self.visits.append(url)

    async def fresh(self, page, state, action=None):
        return True

    async def settled_markdown(self, page):
        return self.url

    async def lists(self, page):
        return []


class Tab:
    url = HOME

    async def title(self):
        return ""


def run(monkeypatch, pick, at_generics="DONE"):
    asked = []

    async def choose(state, goal, history):
        base = {"confidence": 0.9, "alternatives": [], "usage": {}, "latency_ms": 1, "clicks": []}
        if state["url"] == HOME:
            return {**base, "action": state["actions"][0], "operation": "CLICK", "probability": 0.9}
        what = at_generics if state["url"] == GENERICS else "DONE"
        return {**base, "action": {"kind": what.lower(), "label": what}, "operation": what, "probability": 1}

    async def weigh(goal, page, others):
        asked.append((page["url"], [o["url"] for o in others]))
        return pick(page, others), 0.8, {}, 0

    async def met(*a, **k):
        return at_generics == "DONE", {}, 0

    async def nothing(*a, **k):
        return None, None

    async def rank(goal, blocks):
        return [], {}

    for name, fake in (("choose", choose), ("weigh", weigh), ("goal_met", met), ("answered", nothing), ("rank_blocks", rank)):
        monkeypatch.setattr(agent, name, fake)
    monkeypatch.setattr(agent, "BLOCKED_WAIT_SECONDS", 0)
    site = Site()
    return asyncio.run(agent.run(site, "Open the chapter on generics", page=Tab())), site, asked


def test_the_better_link_is_opened_before_done(monkeypatch):
    result, site, asked = run(monkeypatch, lambda page, others: 0 if page["url"] == FUNCTIONS else None)
    assert result["status"] == "done" and result["url"] == GENERICS
    assert asked == [(FUNCTIONS, [GENERICS]), (GENERICS, [FUNCTIONS])]  # never a link to another site


def test_a_page_that_is_the_right_one_stays(monkeypatch):
    result, site, _ = run(monkeypatch, lambda page, others: None)
    assert result["status"] == "done" and site.visits == [FUNCTIONS]


def test_back_to_the_first_page_where_the_other_is_no_better(monkeypatch):
    result, _, asked = run(monkeypatch, lambda page, others: 0)
    assert result["status"] == "done" and result["url"] == FUNCTIONS and len(asked) == 2
    result, _, _ = run(monkeypatch, lambda page, others: 0, at_generics="BLOCKED")
    assert result["status"] == "done" and result["url"] == FUNCTIONS


def test_a_menu_that_does_not_open(monkeypatch):
    """Its link's address is opened after three tries; where the address is not clear, the run goes on without it."""
    class Menu(Site):
        names = [{"label": "@mixin", "url": GENERICS}]
        tries = 0

        async def observe(self, page, after=None, menus=False):
            links = [("At-Rules › @mixin", 7), ("Functions", None)] if self.url == HOME else []
            return {"url": self.url, "title": self.url, "text": self.url, "marker": self.url, "scroll": {}, "actions": [
                {"id": f"e{i}", "node": i, "kind": "click", "role": "link", "label": n, **({"menu": m} if m else {})}
                for i, (n, m) in enumerate(links)]}

        async def links(self, page):
            return self.names if self.url == HOME else []

        async def act(self, page, state, action, text=None):
            if action.get("menu"):
                self.tries += 1
                raise agent.StalePage("The menu did not open")
            await self.goto(page, FUNCTIONS)

    monkeypatch.setitem(globals(), "Site", Menu)
    result, site, _ = run(monkeypatch, lambda page, others: None)
    assert result["status"] == "done" and result["url"] == GENERICS and site.tries == 3
    monkeypatch.setattr(Menu, "names", [{"label": "@mixin", "url": GENERICS}, {"label": "@mixin", "url": FUNCTIONS}])
    result, site, _ = run(monkeypatch, lambda page, others: None)
    assert result["status"] == "done" and result["url"] == FUNCTIONS and site.tries == 3
