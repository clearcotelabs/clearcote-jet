"""A check that the visitor is a person is left to a person: not ticked, and no form is sent past an unticked one."""

import asyncio

import pytest

from clearcote_jet import agent
from clearcote_jet.describe import human_check
from tests.test_agent import FIELD, SCROLL, Page, Session, decision, script


def box(label, **more):
    return {"id": "e9", "kind": "click", "role": "checkbox", "label": label, "checked": "false", **more}


@pytest.mark.parametrize("label", ["I'm not a robot", "I am not a robot", "No soy un robot", "Ik ben geen robot",
                                   "Ich bin kein Roboter", "Je ne suis pas un robot", "Verify you are human", "reCAPTCHA"])
def test_known_by_its_words(label):
    assert human_check(box(label))


@pytest.mark.parametrize("label", ["Acepto los Términos del servicio", "Remember me", "Subscribe to the newsletter",
                                   "Robot vacuum cleaners", "Human resources"])
def test_other_boxes_are_not(label):
    assert not human_check(box(label))


def test_known_by_the_frame_it_sits_in():
    assert human_check(box("Checkbox", frame_url="https://www.google.com/recaptcha/api2/anchor?k=x"))
    assert human_check(box("Checkbox", frame_url="https://newassets.hcaptcha.com/captcha/v1/x/static/hcaptcha.html"))
    assert human_check(box("Verify", frame_url="https://challenges.cloudflare.com/cdn-cgi/challenge-platform/x"))
    assert not human_check(box("Checkbox", frame_url="https://www.google.com/maps/embed"))
    assert not human_check({**box("I'm not a robot"), "kind": "fill"})


class Form(Session):
    """A sign-up form: a field, the check, and the button that sends it."""

    def __init__(self, check, button):
        super().__init__()
        self.check, self.button = check, button

    async def observe(self, page, after=None, menus=False):
        state = await super().observe(page, after, menus)
        return {**state, "actions": [FIELD, self.check, self.button, SCROLL]}


BUTTON = {"id": "e8", "kind": "click", "role": "button", "label": "Create account"}


def test_the_check_is_not_ticked(monkeypatch):
    check = box("I'm not a robot")
    script(monkeypatch, decision("CLICK", check))
    session = Form(check, BUTTON)
    result = asyncio.run(agent.run(session, "Register", page=Page()))
    assert result["status"] == "blocked" and result["reason"] == "bot_check" and session.acts == []
    assert "I'm not a robot" in result["detail"] and "person" in result["detail"]


def test_a_form_is_not_sent_past_an_unticked_check(monkeypatch):
    check = box("No soy un robot")
    script(monkeypatch, decision("CLICK", BUTTON))
    session = Form(check, BUTTON)
    result = asyncio.run(agent.run(session, "Register", page=Page()))
    assert result["status"] == "blocked" and result["reason"] == "bot_check" and session.acts == []


def test_a_check_a_person_ticked_lets_the_form_go(monkeypatch):
    script(monkeypatch, decision("CLICK", BUTTON), decision("DONE"))
    session = Form({**box("I'm not a robot"), "checked": "true"}, BUTTON)
    asyncio.run(agent.run(session, "Register", page=Page()))
    assert session.acts == [("click", None)]


def test_a_box_in_another_language_is_asked_about(monkeypatch):
    async def is_human_check(action, page):
        return action["label"] == "Olen ihminen", {}, 1

    monkeypatch.setattr(agent, "is_human_check", is_human_check)
    for label, stops in (("Olen ihminen", True), ("Hyväksyn ehdot", False)):
        check = box(label)
        script(monkeypatch, decision("CLICK", check), decision("DONE"))
        session = Form(check, BUTTON)
        result = asyncio.run(agent.run(session, "Register", page=Page()))
        assert (result["reason"] == "bot_check") is stops and (session.acts == []) is stops
