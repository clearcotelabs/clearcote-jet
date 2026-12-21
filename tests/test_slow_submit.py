"""A form that answers slowly: a sign-in posts, waits for the server and only then redirects.

On www.clearcotelabs.com (2026-12-21) the redirect came after Jet had given up: the run ended blocked on the login
page and the dashboard opened a few seconds later, so the Profile Manager showed Stuck for a login that worked. A
BLOCKED on the page a button click (or Enter) was just taken on now waits up to SUBMIT_WAIT_SECONDS from that click,
and a replay whose last step sent a form waits the same before it calls itself diverged. No browser, no model calls.
"""

import asyncio
import json

from clearcote_jet import agent
from clearcote_jet.agent import BLOCKED_WAIT_SECONDS, SUBMIT_WAIT_SECONDS
from clearcote_jet.skills import SkillStore, run_with_skill

from test_sync import Capture, no_model, stub_model

LOGIN = "https://cc.example/login"
DASHBOARD = "https://cc.example/dashboard/licenses"
GOAL = "Log in with {{email}} and the password {{password}}. Done when the Licenses page shows."
VALUES = {"email": "anna@one.example", "password": "s3cret-A!"}
SECRET = ["password"]
PLAN = [("TYPE_TEXT", "Email"), ("TYPE_TEXT", "Password"), ("CLICK", "Sign in"), ("BLOCKED", None), ("DONE", None)]


class Page:
    def __init__(self, url=LOGIN):
        self.url = url

    async def title(self):
        return "Sign in" if self.url == LOGIN else "Licenses"

    def is_closed(self):
        return False


class SlowLogin:
    """Sign in disables its button and redirects only once the page has been given `answers_after` seconds: the wait
    of a BLOCKED before this fix (BLOCKED_WAIT_SECONDS) is too short, the submit wait is long enough."""

    closed = direct = False

    def __init__(self, answers_after=12.0):
        self.answers_after, self.email, self.password, self.sent = answers_after, "", "", False
        self.waits, self.acts = [], []

    async def new_tab(self, url=None, reuse_blank=True):
        return Page(url or LOGIN)

    async def observe(self, page, after=None, menus=False):
        if page.url == DASHBOARD:
            actions = [{"id": "e1", "node": 1, "kind": "click", "role": "link", "label": "API keys"}]
            text = "Licenses\nPro plan, 1 key"
        else:
            actions = [{"id": "e1", "node": 1, "kind": "fill", "role": "textbox", "label": "Email", "value": self.email},
                       {"id": "e2", "node": 2, "kind": "fill", "role": "textbox", "label": "Password", "value": ""}]
            if not self.sent:
                actions.append({"id": "e3", "node": 3, "kind": "click", "role": "button", "label": "Sign in"})
            text = "Sign in\nEmail\nPassword" + ("\nSigning in..." if self.sent else "")
        actions.append({"id": "wait", "kind": "wait", "label": "Wait for the page to update"})
        return {"url": page.url, "title": await page.title(), "text": text, "actions": actions,
                "scroll": {"y": 0, "height": 1, "vh": 1},
                "marker": json.dumps([page.url, self.email, bool(self.password), self.sent])}

    async def act(self, page, state, action, text=None):
        self.acts.append((action["kind"], action["label"]))
        if action["kind"] == "fill":
            setattr(self, action["label"].lower(), text)
        elif action["label"] == "Sign in":
            self.sent = True

    async def wait_for_change(self, page, state, seconds=8):
        self.waits.append(round(seconds, 1))
        if self.sent and page.url == LOGIN and seconds >= self.answers_after:
            page.url = DASHBOARD
            return True
        return False

    async def fresh(self, page, state, action=None):
        return True

    async def settled_markdown(self, page):
        return "# Licenses" if page.url == DASHBOARD else "# Sign in"

    async def lists(self, page):
        return []

    async def extract(self, page, spec):
        return []

    async def fetch_json(self, page, request):
        return None

    def capture_json(self, page):
        return Capture()

    def is_gone(self, page):
        return False


def test_the_wait_before_this_fix_is_shorter_than_the_slow_sign_in():
    assert BLOCKED_WAIT_SECONDS < SlowLogin().answers_after <= SUBMIT_WAIT_SECONDS - 5


def test_a_blocked_right_after_sign_in_waits_for_the_server(monkeypatch):
    stub_model(monkeypatch, PLAN)
    site, page = SlowLogin(), Page()
    result = asyncio.run(agent.run(site, GOAL, page=page, values=VALUES, secret=SECRET))
    assert result["status"] == "done", result
    assert page.url == DASHBOARD
    assert site.waits and site.waits[0] > BLOCKED_WAIT_SECONDS  # the submit wait, not the 6 s one


def test_a_sign_in_that_never_answers_still_ends_blocked(monkeypatch):
    stub_model(monkeypatch, PLAN[:3] + [("BLOCKED", None)])
    site = SlowLogin(answers_after=10_000)
    result = asyncio.run(agent.run(site, GOAL, page=Page(), values=VALUES, secret=SECRET))
    assert result["status"] == "blocked"
    # one submit wait (what is left of SUBMIT_WAIT_SECONDS), then the usual one: never more
    assert len(site.waits) == 2 and site.waits[0] > BLOCKED_WAIT_SECONDS and site.waits[1] == BLOCKED_WAIT_SECONDS


def test_a_blocked_with_no_form_sent_waits_as_before(monkeypatch):
    stub_model(monkeypatch, [("BLOCKED", None)])
    site = SlowLogin()
    result = asyncio.run(agent.run(site, "Read the page", page=Page()))
    assert result["status"] == "blocked" and site.waits == [BLOCKED_WAIT_SECONDS]


def test_a_link_click_is_not_a_form_sent(monkeypatch):
    assert not agent._submits({"kind": "click", "role": "link", "label": "Docs"})
    assert not agent._submits({"kind": "click", "role": "button", "label": "OK", "dialog": "accept"})
    assert agent._submits({"kind": "click", "role": "button", "label": "Sign in"})
    assert agent._submits({"kind": "key", "key": "Enter", "label": "Press Enter"})


def test_a_replay_waits_for_a_slow_sign_in_instead_of_diverging(monkeypatch, tmp_path):
    store = SkillStore(tmp_path)
    stub_model(monkeypatch, PLAN)
    learned = asyncio.run(run_with_skill(SlowLogin(), GOAL, url=LOGIN, page=Page(), store=store, values=VALUES,
                                         secret=SECRET))
    assert learned["status"] == "done" and learned["skill"]["used"] == "learned", learned
    no_model(monkeypatch)
    site, page = SlowLogin(), Page()
    again = asyncio.run(run_with_skill(site, GOAL, url=LOGIN, page=page, store=store, values=VALUES, secret=SECRET))
    assert again["status"] == "done" and again["skill"]["used"] == "replayed", again
    assert page.url == DASHBOARD and site.waits and site.waits[0] > BLOCKED_WAIT_SECONDS
