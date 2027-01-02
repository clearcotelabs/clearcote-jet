"""A changed value is worked out before the answer is read; a list filtered by a plural is filtered again without it."""

from clearcote_jet.describe import next_of, starts_over, typed_in_vain, uncalculated, unlisted, unsearched, without_unit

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


def test_typing_the_first_search_again_is_starting_over():
    search = {"kind": "fill", "label": "Search"}

    def opened(name, n):
        return step(name, "click", f"https://x.test/{n}", led_to=f"https://x.test/{n + 1}")
    typed = step("Search", text="Douglas Adams")
    assert starts_over(search, STATE, [typed, opened("Douglas Adams", 1), opened("Cambridge", 2), opened("United Kingdom", 3)])
    assert not starts_over(search, STATE, [typed, opened("Douglas Adams", 1)])
    assert not starts_over({"kind": "fill", "label": "Name"}, STATE, [typed, opened("a", 1), opened("b", 2)])
    assert not starts_over(search, STATE, [])


def test_two_names_go_in_one_by_one():
    box = {"kind": "fill", "label": "Search for a country"}
    both = step("Search for a country", text="Japan and Brazil")
    assert next_of("Japan and Brazil", box, STATE, []) == "Japan and Brazil"  # first as the goal says it
    assert next_of("Japan and Brazil", box, STATE, [both]) == "Japan"
    assert next_of("Japan and Brazil", box, STATE, [both, step("Search for a country", text="Japan")]) == "Brazil"
    assert next_of("Brazil", box, STATE, [both, step("Search for a country", text="Brazil")]) == "Brazil"


def test_a_unit_the_field_prints_itself_is_left_out():
    height = {"kind": "fill", "label": "Height"}
    assert without_unit("180 cm", height, {"text": "Sex\nHeight\ncm\nWeight\nkg"}) == "180"
    assert without_unit("180 cm", height, {"text": "Height\nWeight\nkg"}) == "180 cm"
    assert without_unit("about 180 cm", height, {"text": "Height\ncm"}) == "about 180 cm"


def test_a_search_that_was_only_typed_is_sent_before_done():
    go = {"kind": "click", "role": "button", "label": "Search"}
    shop = {"url": URL, "actions": [go]}
    assert unsearched("Put a dog in the cart", shop, [step("textbox", text="dog")]) is go
    assert unsearched("Type dog in the box, do not search", shop, [step("textbox", text="dog")]) is None
    assert unsearched("Put a dog in the cart", shop, [step("textbox", text="dog"), step("Search", "click")]) is None
    assert unsearched("Put a dog in the cart", {"url": URL, "actions": [go, go]}, [step("textbox", text="dog")]) is None


def test_the_same_words_in_the_same_field_again():
    dog = step("Search", text="dog")
    assert typed_in_vain([dog, step("Press Enter", "key"), dog])
    assert not typed_in_vain([dog]) and not typed_in_vain([dog, step("Search", text="cat")]) and not typed_in_vain([])
    assert not typed_in_vain([dog, dog, step("Open", "click")]) and not typed_in_vain([{**dog, "adds": True}] * 2)
    assert typed_in_vain([{**dog, "adds": True}] * 3)
    assert not typed_in_vain([dog, step("Dates", "click"), dog])


def test_a_row_that_only_says_loading_is_no_suggestion():
    from clearcote_jet.browser import LOADING

    assert all(LOADING.fullmatch(t) for t in ("Loading #1", "Loading...", "loading", "Laden…"))
    assert not any(LOADING.fullmatch(t) for t in ("Loading dock", "Lisbon Portugal", "Downloading 3", ""))
