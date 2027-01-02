"""A run that gets stuck goes back for a link that looked likely too, but only if it has just looked around since."""

import asyncio

from clearcote_jet import agent
from clearcote_jet.agent import way_not_taken, without_spent_search
from clearcote_jet.describe import turns_page

FORK = {"url": "https://x.test/", "label": "Popular", "role": "link", "p": 0.3, "step": 0}


def click(label, url, looked=True):
    return {"kind": "click", "action": label, "url": url, "led_to": url + "next", **({"looked": True} if looked else {})}


def test_the_likeliest_link_passed_over_is_taken():
    history = [click("find more", "https://x.test/"), {"kind": "scroll", "action": "Scroll down", "url": "https://x.test/next"}]
    assert way_not_taken([FORK, {**FORK, "label": "Help", "p": 0.2}], history) is FORK
    assert way_not_taken([], history) is None


def test_a_doubted_page_settles_for_a_less_likely_link():
    history, faint = [click("find more", "https://x.test/")], {**FORK, "p": 0.1}
    assert way_not_taken([faint], history) is None  # stuck: only a likely one
    assert way_not_taken([faint], history, least=agent.DETOUR_MIN) is faint


def test_not_twice_and_not_after_something_was_changed():
    first = click("find more", "https://x.test/")
    assert way_not_taken([FORK], [first, click("Popular", "https://x.test/")]) is None
    assert way_not_taken([FORK], [first, {"kind": "fill", "action": "Name", "url": "https://x.test/next"}]) is None
    assert way_not_taken([FORK], [first, click("Add to cart", "https://x.test/next", looked=False)]) is None
    # a search that found nothing only looked
    search = {"kind": "fill", "action": "Search", "url": "https://x.test/", "looked": True}
    assert way_not_taken([FORK], [search, click("GO", "https://x.test/")]) is FORK
    # what was done before that choice stays done: going back to it is no risk
    assert way_not_taken([{**FORK, "step": 1}], [{"kind": "fill", "action": "Name", "url": "https://x.test/"}, first])


def test_a_search_that_led_nowhere_is_not_typed_again():
    state = {"actions": [{"kind": "fill", "label": "Search"}, {"kind": "fill", "label": "Name"}]}
    search = {"kind": "fill", "action": "Search", "url": "https://x.test/", "looked": True}
    assert without_spent_search(state, [search]) is state
    left = without_spent_search(state, [search, {"kind": "back", "action": "Go back"}])
    assert [a["label"] for a in left["actions"]] == ["Name"]


def test_another_page_of_the_same_list_is_no_other_way():
    for label in ("Next", "Next »", "Pages › Next", "Pages › Archive", "‹ Previous", "Older posts", "2", "Page 12", "»", "Volgende pagina"):
        assert turns_page({"label": label}), label
    for label in ("Popular", "Next steps", "Last Christmas", "First aid", "2026", "1984", "Previous winners", "Top 100", ""):
        assert not turns_page({"label": label}), label


class Site:
    """Home has two links; "find more" is a dead end, "Popular" leads to the list."""
    direct, closed, last_diff = False, False, ""

    def __init__(self, busy=False):
        self.url, self.visits = "https://x.test/", []

    def is_gone(self, page):
        return False

    async def observe(self, page, after=None, menus=False):
        link = lambda n, label: {"id": f"e{n}", "node": n, "kind": "click", "role": "link", "label": label}  # noqa: E731
        names = {"https://x.test/": ["find more", "Popular", "Next"]}.get(self.url, [])
        return {"url": self.url, "title": "", "text": self.url, "marker": self.url, "scroll": {},
                "actions": [link(i + 1, n) for i, n in enumerate(names)]}

    async def act(self, page, state, action, text=None):
        self.url = page.url = {"find more": "https://x.test/all", "Popular": "https://x.test/top"}[action["label"]]
        self.visits.append(self.url)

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
    url = "https://x.test/"

    async def title(self):
        return ""


def test_a_stuck_run_goes_back_once_and_takes_the_other_link(monkeypatch):
    async def choose(state, goal, history):
        at = state["url"]
        base = {"confidence": 0.3, "alternatives": [], "usage": {}, "latency_ms": 1, "clicks": []}
        if at.endswith("/top"):
            return {**base, "action": {"kind": "done", "label": "DONE"}, "operation": "DONE", "probability": 1}
        if at.endswith("/all"):
            return {**base, "action": {"kind": "blocked", "label": "BLOCKED"}, "operation": "BLOCKED", "probability": 1}
        more, popular, turn = state["actions"][:3]
        return {**base, "action": more, "operation": "CLICK", "probability": 0.6, "clicks": [(more, 0.4), (turn, 0.35), (popular, 0.25)]}

    async def not_met(*a, **k):
        return False, {}, 0

    async def nothing(*a, **k):
        return None, None

    async def rank(goal, blocks):
        return [], {}

    monkeypatch.setattr(agent, "choose", choose)
    monkeypatch.setattr(agent, "goal_met", not_met)
    monkeypatch.setattr(agent, "answered", nothing)
    monkeypatch.setattr(agent, "rank_blocks", rank)
    site = Site()
    result = asyncio.run(agent.run(site, "Open yesterday's list", page=Tab()))
    assert result["status"] == "done" and site.visits == ["https://x.test/all", "https://x.test/", "https://x.test/top"]
    assert [h["kind"] for h in result["trace"]] == ["click", "back", "click"]


def test_a_done_that_a_second_look_doubts_is_not_taken_at_once(monkeypatch):
    seen = []

    async def choose(state, goal, history):
        base = {"confidence": 0.3, "alternatives": [], "usage": {}, "latency_ms": 1, "clicks": []}
        seen.append((state["url"], bool(state.get("doubt"))))
        if state["url"].endswith("/all") and state.get("doubt"):
            return {**base, "action": {"kind": "blocked", "label": "BLOCKED"}, "operation": "BLOCKED", "probability": 1}
        if state["url"] != "https://x.test/":
            return {**base, "action": {"kind": "done", "label": "DONE"}, "operation": "DONE", "probability": 1}
        more, popular, _ = state["actions"][:3]
        return {**base, "action": more, "operation": "CLICK", "probability": 0.6, "clicks": [(more, 0.6), (popular, 0.3)]}

    async def met(goal, history, page, least=0.8):
        return page["url"].endswith("/top"), {}, 0

    async def second(goal, history, page):
        right = page["url"].endswith("/top")
        return right, {"doubt": not right}, {}, 0

    async def nothing(*a, **k):
        return None, None

    async def rank(goal, blocks):
        return [], {}

    for name, fake in (("choose", choose), ("goal_met", met), ("second_look", second), ("answered", nothing), ("rank_blocks", rank)):
        monkeypatch.setattr(agent, name, fake)
    result = asyncio.run(agent.run(Site(), "Open yesterday's list", page=Tab()))
    assert result["status"] == "done" and result["url"] == "https://x.test/top"
    assert ("https://x.test/all", True) in seen and ("https://x.test/top", True) not in seen
