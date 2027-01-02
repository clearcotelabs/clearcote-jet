"""A changed value is worked out before the answer is read; a list filtered by a plural is filtered again without it."""

from clearcote_jet.describe import uncalculated, unlisted

URL = "https://x.test/mortgage"
GO = {"kind": "click", "role": "button", "label": "Calculate"}
STATE = {"url": URL, "actions": [{"kind": "click", "role": "button", "label": "Save this calculation"}, GO]}


def step(action, kind="fill", url=URL, **more):
    return {"kind": kind, "action": action, "url": url, **more}


def test_calculate_is_pressed_after_a_changed_value():
    assert uncalculated(STATE, [step("Interest rate", text="5%")]) is GO
    assert uncalculated(STATE, [step("Interest rate"), step("Scroll down", "scroll")]) is GO
    assert uncalculated(STATE, [step("Calculate", "click"), step("Term", "select")]) is GO


def test_not_when_it_was_pressed_or_nothing_was_changed():
    for history in ([], [step("Scroll down", "scroll")], [step("Rate"), step("Calculate", "click")], [step("Rate", url="https://x.test/other")]):
        assert uncalculated(STATE, history) is None
    assert uncalculated({"url": URL, "actions": [GO, GO]}, [step("Rate")]) is None
    assert uncalculated({"url": URL, "actions": [{**GO, "label": "Calculate and order"}]}, [step("Rate")]) is None


def test_a_plural_the_list_does_not_know():
    field = {"kind": "fill", "role": "combobox", "label": "Search currencies"}

    def options(*names):
        return {"url": URL, "actions": [field, *({"kind": "click", "role": "option", "label": n} for n in names)]}
    typed = [step("Search currencies", text="euros")]
    assert unlisted(options("LUF Luxembourg Franc", "XEU European Currency Unit"), typed) == (field, "euro")
    assert unlisted(options("Euros and coins"), typed) is None
    assert unlisted(options(), typed) is None  # no list: nothing to go by
    assert unlisted(options("Peru"), [step("Search currencies", text="Swiss")]) is None
    assert unlisted(options("Peru"), [step("Search currencies", text="euro")]) is None
