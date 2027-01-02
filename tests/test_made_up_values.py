"""A goal that asks for random values gets them made in code: unique per run, and the same person throughout."""

import asyncio
import re

from clearcote_jet import agent
from clearcote_jet.values import KINDS, MadeUp
from tests.test_agent import FIELD, Page, Session, decision, script


def test_one_person_per_run_and_another_the_next():
    a, b = MadeUp(), MadeUp()
    assert a.value("email") == a.value("email") and a.value("password") == a.value("password")  # asked again: the same
    assert a.value("email") != b.value("email") and a.value("password") != b.value("password")
    assert a.value("full_name") == f'{a.value("first_name")} {a.value("last_name")}'
    assert a.value("first_name").lower() in a.value("email") and a.value("email").endswith("@example.com")
    assert set(a.values) <= set(KINDS)


def test_a_password_has_every_kind_of_character():
    for _ in range(50):
        p = MadeUp().value("password")
        assert len(p) == 16 and all(re.search(c, p) for c in ("[a-z]", "[A-Z]", "[0-9]", "[^a-zA-Z0-9]"))


def test_the_address_can_be_given_a_domain_that_receives_mail(monkeypatch):
    monkeypatch.setenv("JET_MADE_UP_EMAIL_DOMAIN", "@Inbox.Test")
    assert MadeUp().value("email").endswith("@inbox.test")


def made_up(monkeypatch, asks, kind, maybe=None):
    async def asks_made_up(goal):
        return asks, {"input_tokens": 10}, 1

    async def made_up_kind(context, kinds):
        return kind, maybe, {"input_tokens": 10}, 1

    monkeypatch.setattr(agent, "asks_made_up", asks_made_up)
    monkeypatch.setattr(agent, "made_up_kind", made_up_kind)


def test_a_goal_that_asks_for_random_values_gets_one_and_reports_it(monkeypatch):
    calls = script(monkeypatch, decision("TYPE_TEXT", FIELD), decision("DONE"))
    made_up(monkeypatch, True, "email")
    session = Session()
    result = asyncio.run(agent.run(session, "Fill in the form with random, unique values", page=Page()))
    typed = session.acts[0][1]
    assert typed.endswith("@example.com") and "." in typed.split("@")[0]
    assert result["made_up"] == {"email": typed} and calls["value"] == 0  # no model was asked for the value


def test_a_field_the_goal_gives_itself_keeps_its_value(monkeypatch):
    calls = script(monkeypatch, decision("TYPE_TEXT", FIELD), decision("DONE"))
    made_up(monkeypatch, True, None)
    session = Session()
    result = asyncio.run(agent.run(session, "Fill in A-4417 and a random password", page=Page()))
    assert session.acts == [("fill", "A-4417")] and "made_up" not in result and calls["value"] == 1


def test_any_other_goal_is_as_before(monkeypatch):
    calls = script(monkeypatch, decision("TYPE_TEXT", FIELD), decision("DONE"))
    made_up(monkeypatch, False, "email")
    session = Session()
    result = asyncio.run(agent.run(session, "Reader A-4417", page=Page()))
    assert session.acts == [("fill", "A-4417")] and "made_up" not in result and calls["value"] == 1


def test_a_field_the_goal_has_no_value_for_gets_the_likeliest_made_up_one(monkeypatch):
    script(monkeypatch, decision("TYPE_TEXT", FIELD), decision("DONE"))
    made_up(monkeypatch, True, None, maybe="full_name")

    async def field_text(context):
        raise agent.NeedsInput("Item")

    monkeypatch.setattr(agent, "field_text", field_text)
    session = Session()
    result = asyncio.run(agent.run(session, "Fill in the form with random, unique values", page=Page()))
    assert result["made_up"] == {"full_name": session.acts[0][1]} and " " in session.acts[0][1]
