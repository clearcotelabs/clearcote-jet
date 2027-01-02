"""A secret that belongs to one website: typed there and nowhere else, and only its name is ever shown."""

import asyncio
import json

import pytest

from clearcote_jet import agent, mcp_server, model, skills
from clearcote_jet.slots import SECRETS, Values, WrongSite
from test_agent import FIELD, Page, decision, script
from test_agent import Session as Loop

PW = "Tr0ub&dor 3"
HOME = "https://catalogue.example"


class Session(Loop):
    def __init__(self, *at, **kw):
        super().__init__(**kw)
        self.at, self.where = at or (HOME,), []

    async def origins(self, page, action=None):
        return self.at

    async def act(self, page, state, action, text=None, only_on=None):
        self.where.append(only_on)
        await super().act(page, state, action, text)


def typing(monkeypatch, text="{{SHOP}}"):
    script(monkeypatch, decision("TYPE_TEXT", FIELD), decision("DONE"))

    async def field_text(context):
        assert PW not in json.dumps(context)
        return text, {"latency_ms": 1, "usage": {}, "billed": True}
    monkeypatch.setattr(agent, "field_text", field_text)


TASK = dict(values={"SHOP": PW}, secret=["SHOP"], only_on={"SHOP": [HOME]})


def test_it_is_typed_on_its_own_website(monkeypatch):
    typing(monkeypatch)
    session = Session()
    r = asyncio.run(agent.run(session, "Log in with {{SHOP}}", page=Page(), **TASK))
    assert session.acts == [("fill", PW)] and session.where == [{HOME}] and PW not in json.dumps(r, default=str)


@pytest.mark.parametrize("at", [("https://catalogue.example.evil.test",), ("http://catalogue.example",), (HOME, "https://evil.test"), ("null",),
                                ("https://evil.test", HOME), ("https://catalogue.example:8443",)])
def test_it_is_typed_nowhere_else(monkeypatch, at):
    typing(monkeypatch)
    session = Session(*at)
    r = asyncio.run(agent.run(session, "Log in with {{SHOP}}", page=Page(), **TASK))
    assert session.acts == [] and (r["status"], r["reason"]) == ("blocked", "wrong_site")
    assert HOME in r["detail"] and PW not in json.dumps(r, default=str)


def test_it_goes_into_no_address_and_no_script():
    v = Values({"SHOP": PW, "q": "tents"}, only_on={"SHOP": [HOME]})
    assert v.secret == {"SHOP"} and v.fill_static("{{q}} {{SHOP}}") == "tents {{SHOP}}" and v.fill("{{q}}") == "tents"
    with pytest.raises(WrongSite):
        v.fill("https://evil.test/?p={{SHOP}}")
    two = Values({"A": "aaaa", "B": "bbbb"}, only_on={"A": ["https://a.test"], "B": ["https://b.test"]})
    with pytest.raises(WrongSite):
        two.fill("{{A}}{{B}}", ("https://a.test",))


@pytest.mark.parametrize("at,typed", [((HOME,), [("fill", PW)]), (("https://evil.test",), [])])
def test_a_replay_keeps_to_it_too(at, typed):
    skill = {"version": 2, "goal": "Log in with {{SHOP}}", "start_url": Page.url, "slots": ["SHOP"], "secret": ["SHOP"],
             "steps": [{"kind": "fill", "role": "textbox", "label": "Reader number", "text": "{{SHOP}}"}], "end": {"url": Page.url, "lines": []}}
    session = Session(*at)
    r = asyncio.run(skills.replay(session, skill, Page(), values=Values(**{k: v for k, v in TASK.items()})))
    assert session.acts == typed and PW not in json.dumps(r, default=str)
    assert r["status"] == ("done" if typed else "diverged")


@pytest.mark.parametrize("text,origin", [
    ("https://shop.example", "https://shop.example"), ("https://Shop.Example/", "https://shop.example"), ("https://shop.example:443", "https://shop.example"),
    ("https://shop.example:8443", "https://shop.example:8443"), ("http://localhost:3000", "http://localhost:3000"), ("http://shop.example", None),
    ("https://*.shop.example", None), ("shop.example", None), ("https://shop.example/login", None), ("https://a:b@shop.example", None),
    ("https://shop.example:x", None), ("", None)])
def test_which_addresses_are_a_website(text, origin):
    assert mcp_server._origin(text) == origin


class Ctx:
    async def report_progress(self, *a, **k):
        pass


@pytest.fixture
def server(monkeypatch):
    for k in list(mcp_server.os.environ):
        if k.startswith(mcp_server.SECRET_VAR):
            monkeypatch.delenv(k)
    monkeypatch.setenv("CLEARCOTE_JET_SECRET_SHOP", PW)
    monkeypatch.setenv("CLEARCOTE_JET_SECRET_SHOP_ORIGIN", HOME)
    got = {}

    async def run(session, goal, **kw):
        got.update(kw, goal=goal, hidden=SECRETS.get())
        return {**agent.stopped(Page(), "done", f"typed {PW}"), "markdown": "welcome Tr0ub%26dor+3", "title": PW}

    class Shared(mcp_server.Browser):
        async def _get_session(self):
            return self.session
    b = Shared()
    b.session = Session()

    async def new_tab(url):
        p = Page()
        p.is_closed = lambda: False
        return p
    b.session.new_tab = new_tab

    async def public(url):
        return None
    monkeypatch.setattr(mcp_server, "browser", b)
    monkeypatch.setattr(mcp_server, "_refuse_private", public)
    monkeypatch.setattr(mcp_server, "run", run)
    return got


def browse(goal, **kw):
    return asyncio.run(mcp_server.browse(goal, Ctx(), url=Page.url, reuse=False, **kw))


def test_browse_takes_the_name_and_never_shows_the_value(server):
    reply = browse("Log in with {{SHOP}}", secrets=["SHOP"])
    assert server["values"] == {"SHOP": PW} and server["only_on"] == {"SHOP": [HOME]} and server["secret"] == ["SHOP"]
    assert PW not in reply and "Tr0ub%26" not in reply and reply.count("{{SHOP}}") >= 3
    assert server["hidden"] == ((PW, "{{SHOP}}"),)  # and no model request holds it


@pytest.mark.parametrize("goal,kw,says", [
    ("Log in with {{OTHER}}", {"secrets": ["OTHER"]}, "CLEARCOTE_JET_SECRET_OTHER"), ("Log in", {"secrets": ["SHOP"]}, "not in the goal"),
    ("{{SHOP}}", {"secrets": ["SHOP"], "values": {"SHOP": "x"}}, "both"), ("{{SHOP_ORIGIN}}", {"secrets": ["SHOP_ORIGIN"]}, "not a secret's name"),
    ("{{PATH}}", {"secrets": ["../PATH"]}, "not a secret's name")])
def test_browse_refuses_a_secret_it_cannot_use(server, goal, kw, says):
    reply = browse(goal, **kw)
    assert reply.startswith("status: error") and says in reply and PW not in reply and not server


@pytest.mark.parametrize("origin", ["", "http://shop.example", "https://shop.example,nonsense"])
def test_a_secret_without_its_website_is_not_used(server, monkeypatch, origin):
    monkeypatch.setenv("CLEARCOTE_JET_SECRET_SHOP_ORIGIN", origin)
    assert "_ORIGIN" in browse("Log in with {{SHOP}}", secrets=["SHOP"]) and not server


def test_plain_values_fill_a_template(server):
    browse("Search for {{q}}", values={"q": "tents"})
    assert server["values"] == {"q": "tents"} and server["secret"] == []


def test_a_later_snapshot_does_not_show_it_either(server):
    mcp_server.browser.session.screen = f"Signed in as {PW}"
    reply = asyncio.run(mcp_server.snapshot(url=Page.url))
    assert PW not in reply and "Signed in as {{SHOP}}" in reply


def test_a_model_request_never_holds_it():
    hidden = SECRETS.set(((PW, "{{SHOP}}"),))
    try:
        assert PW not in json.dumps(model.redact({"state": {"text": f"x {PW}"}}))
    finally:
        SECRETS.reset(hidden)
