"""A secret stays out of results, steps, saved skills and model requests in the forms a page and its address write it
in too. Found on 2026-12-24: a login form with method=get put the password in the address as p%26ss..., and only the
password as typed was looked for."""

import asyncio
import base64
import html
import json
from urllib.parse import quote, quote_plus

import pytest

from clearcote_jet import agent
from clearcote_jet.skills import SkillStore, run_with_skill
from clearcote_jet.slots import Values, redact

from test_sync import A, GOAL, SECRET, START, Page, Shop, stub_model

PW = "p&ss wörd/1\"+<é😀"
WAYS = {
    "typed": PW, "address": quote(PW, safe=""), "address, lower case": quote(PW, safe="").replace("%C3%B6", "%c3%b6"),
    "form": quote_plus(PW), "address, slash kept": quote(PW), "address in an address": quote(quote_plus(PW), safe=""),
    "html": html.escape(PW), "json": json.dumps(PW)[1:-1], "json, letters kept": json.dumps(PW, ensure_ascii=False)[1:-1],
    "json in json": json.dumps(json.dumps(PW))[3:-3],
}


@pytest.mark.parametrize("way", WAYS)
def test_a_secret_is_hidden_however_it_is_written(way):
    said = Values({"password": PW}, ["password"]).mask(f"see {WAYS[way]} here")
    assert said == "see {{password}} here"
    body = {"state": {"url": f"https://a.example/in?pw={WAYS[way]}&x=1", "n": 3, "none": None}, "list": [WAYS[way]]}
    assert redact(body, ((PW, "{{password}}"),)) == {"state": {"url": "https://a.example/in?pw={{password}}&x=1", "n": 3,
                                                               "none": None}, "list": ["{{password}}"]}


def test_other_text_is_left_alone():
    v = Values({"password": PW, "pin": "12.4"}, ["password", "pin"])
    for text in ("p&ss word/1", "12x4", "https://a.example/?q=p%26ss", base64.b64encode(b"hello").decode()):
        assert v.mask(text) == text


class AddressShop(Shop):
    """Ordering sends the form in the address."""

    async def act(self, page, state, action, text=None):
        await super().act(page, state, action, text)
        if action["label"] == "Place order":
            page.url = f"{START}?email={quote_plus(self.email)}&password={quote_plus(self.password)}"


def test_a_password_in_the_address_leaves_nothing_behind(monkeypatch, tmp_path):
    values, steps = {**A, "password": PW}, []
    calls, store, site = stub_model(monkeypatch), SkillStore(tmp_path), AddressShop()
    result = asyncio.run(run_with_skill(site, GOAL, url=START, page=Page(), store=store, values=values, secret=SECRET,
                                        on_step=steps.append))
    assert result["status"] == "done" and site.password == PW
    again = asyncio.run(run_with_skill(AddressShop(), GOAL, url=START, page=Page(), store=store, values=values,
                                       secret=SECRET, on_step=steps.append))
    assert again["skill"]["used"] == "replayed"
    saved = "".join(f.read_text(encoding="utf-8") for f in tmp_path.glob("*.json"))
    asked = json.dumps(redact(calls["seen"], ((PW, "{{password}}"),)), default=str)  # as model.post_json sends it
    for left in (json.dumps(result), json.dumps(again), json.dumps(steps), saved, asked):
        assert not any(json.dumps(way)[1:-1] in left or way in left for way in WAYS.values())
        assert "{{password}}" in left
    assert agent.SECRETS.get() == ()
