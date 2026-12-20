"""What the stuck-task benchmark (bench/) turned up, pinned without a browser: values that keep their punctuation and
run past five words, keys named in the goal, Enter offered after typing, a BLOCKED that waits for the page first, the
same useless step not repeated, and a page dialog shown and answered."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from clearcote_jet import agent
from clearcote_jet.agent import goal_keys
from clearcote_jet.browser import answer_dialog, dialog_state
from clearcote_jet.model import goal_spans, long_values


def test_a_value_keeps_its_punctuation():
    spans = goal_spans("Log in with username tomsmith and password SuperSecretPassword!")
    assert "SuperSecretPassword!" in spans and "SuperSecretPassword" in spans
    assert "tomsmith" in spans  # sentence punctuation still comes off: "tomsmith," is never offered
    assert "Hunter2?" in goal_spans("Use the password Hunter2?.")


def test_long_values_come_whole_and_first():
    goal = "Write a blog post titled Autumn update with the text Our new office opens in October, and publish it."
    assert "Our new office opens in October" in long_values(goal)
    assert goal_spans(goal).index("Our new office opens in October") < goal_spans(goal).index("Autumn")
    assert long_values('Reply "Thanks, we will be there at nine on Friday" to Anna') == [
        "Thanks, we will be there at nine on Friday"]
    assert long_values("Set the budget to 750 euros") == []  # nothing longer than five words is introduced


def test_keys_only_when_the_goal_speaks_of_pressing():
    assert [k["key"] for k in goal_keys("Press the Escape key in the input box")] == ["Escape"]
    assert [k["key"] for k in goal_keys("Type hello and hit Enter, then press Tab")] == ["Enter", "Tab"]
    assert goal_keys("Enter your name and email") == []
    assert goal_keys("Go to the home page") == []


class Dialog:
    def __init__(self, kind, message, default=""):
        self.type, self.message, self.default_value = kind, message, default
        self.answer = None

    async def accept(self, text=None):
        self.answer = ("accept", text)

    async def dismiss(self):
        self.answer = ("dismiss", None)


def page_with(dialog):
    return SimpleNamespace(url="https://x.test/", _ca_dialogs=True, _ca_dialog=dialog, _ca_dialog_text=None)


def test_a_prompt_is_shown_typed_into_and_accepted():
    d = Dialog("prompt", "I am a JS prompt")
    page = page_with(d)
    state = dialog_state(page)
    assert "prompt dialog: I am a JS prompt" in state["text"]
    kinds = {a["dialog"]: a["kind"] for a in state["actions"]}
    assert kinds == {"accept": "click", "dismiss": "click", "type": "fill"}
    asyncio.run(answer_dialog(page, "type", "hello jet"))
    assert dialog_state(page)["marker"] != state["marker"]  # the typed answer is a change the loop sees
    asyncio.run(answer_dialog(page, "accept"))
    assert d.answer == ("accept", "hello jet") and page._ca_dialog is None


def test_a_confirm_can_be_cancelled_and_an_alert_has_ok_only():
    d = Dialog("confirm", "Delete this address?")
    asyncio.run(answer_dialog(page_with(d), "dismiss"))
    assert d.answer == ("dismiss", None)
    assert [a["dialog"] for a in dialog_state(page_with(Dialog("alert", "Saved")))["actions"]] == ["accept"]


# --- the loop, with a scripted session and model -------------------------------------------------------------------

def state(marker, actions, url="https://x.test/"):
    return {"url": url, "title": "", "text": marker, "marker": marker, "scroll": {"y": 0, "height": 1, "vh": 1},
            "actions": actions + [{"id": "wait", "kind": "wait", "label": "Wait for the page to update"}]}


class Session:
    direct = False
    closed = False
    last_diff = ""

    def __init__(self, states, change_after_wait=None):
        self.states, self.acted, self.waits = list(states), [], 0
        self.change_after_wait = change_after_wait

    async def new_tab(self, url=None):
        return SimpleNamespace(url="https://x.test/", context=SimpleNamespace(request=None), title=self._title)

    async def _title(self):
        return ""

    async def observe(self, page, after=None, menus=False):
        return self.states[0] if len(self.states) == 1 else self.states.pop(0)

    async def fresh(self, page, state, action=None):
        return True

    async def act(self, page, state, action, text=None):
        self.acted.append((action["kind"], action["label"], text))

    async def wait_for_change(self, page, state, seconds=8):
        self.waits += 1
        if self.change_after_wait:
            self.states = [self.change_after_wait]
            return True
        return False

    async def settled_markdown(self, page):
        return ""

    async def lists(self, page):
        return []

    def is_gone(self, page):
        return False

    def capture_json(self, page):
        return None


def scripted(monkeypatch, answers):
    answers = list(answers)

    async def choose(state, goal, history):
        op, label = answers.pop(0)
        action = next((a for a in state["actions"] if a.get("label") == label), {"kind": op.lower(), "label": op,
                                                                                  "id": op})
        return {"action": action, "operation": op, "probability": 1.0, "confidence": 1.0, "alternatives": [],
                "usage": {}, "latency_ms": 1}
    monkeypatch.setattr(agent, "choose", choose)


def test_blocked_waits_for_the_page_once_then_decides_again(monkeypatch):
    loading = state("Loading...", [{"id": "e1", "node": 1, "kind": "click", "role": "button", "label": "Start"}])
    loaded = state("Hello World!", [])
    scripted(monkeypatch, [("BLOCKED", None), ("DONE", None)])
    session = Session([loading], change_after_wait=loaded)
    result = asyncio.run(agent.run(session, "Click Start and read the text", url="https://x.test/"))
    assert session.waits == 1 and result["status"] == "done"


def test_a_step_that_changed_nothing_is_not_offered_again_on_that_page(monkeypatch):
    save = {"id": "e1", "node": 1, "kind": "click", "role": "button", "label": "Save"}
    other = {"id": "e2", "node": 2, "kind": "click", "role": "button", "label": "Publish"}
    page = state("Editor", [save, other])
    seen = []

    async def choose(state, goal, history):
        labels = [a["label"] for a in state["actions"]]
        seen.append(labels)
        # A model that keeps wanting Save while it is offered, then Publish, then is done.
        want = "Save" if "Save" in labels else "Publish" if ("click", "Publish", None) not in session.acted else None
        if want:
            action = next(a for a in state["actions"] if a["label"] == want)
            return {"action": action, "operation": "CLICK", "probability": 1, "confidence": 1, "alternatives": [],
                    "usage": {}, "latency_ms": 1}
        return {"action": {"kind": "done", "label": "DONE"}, "operation": "DONE", "probability": 1, "confidence": 1,
                "alternatives": [], "usage": {}, "latency_ms": 1}
    monkeypatch.setattr(agent, "choose", choose)
    session = Session([page])
    asyncio.run(agent.run(session, "Publish the post", url="https://x.test/"))
    assert [a[1] for a in session.acted] == ["Save", "Publish"]  # Save changed nothing: not clicked twice
    assert "Save" in seen[1] and "Save" not in seen[2]  # asked again with Save, then shown the page without it


def test_enter_is_offered_after_typing(monkeypatch):
    field = {"id": "e1", "node": 1, "kind": "fill", "role": "searchbox", "label": "Search site"}
    seen = []

    async def choose(state, goal, history):
        seen.append([a["label"] for a in state["actions"]])
        if len(seen) == 1:
            return {"action": field, "operation": "TYPE_TEXT", "probability": 1, "confidence": 1, "alternatives": [],
                    "usage": {}, "latency_ms": 1}
        return {"action": {"kind": "done", "label": "DONE"}, "operation": "DONE", "probability": 1, "confidence": 1,
                "alternatives": [], "usage": {}, "latency_ms": 1}

    async def field_text(context):
        return "walnut", {"latency_ms": 1, "model": "x"}
    monkeypatch.setattr(agent, "choose", choose)
    monkeypatch.setattr(agent, "field_text", field_text)
    session = Session([state("Shop", [field]), state("Shop typed", [field])])
    asyncio.run(agent.run(session, "Search the shop for walnut", url="https://x.test/"))
    assert not any("Press Enter" in label for label in seen[0])
    assert any("Press Enter in 'Search site'" in label for label in seen[1])


@pytest.mark.parametrize("goal", ["Fill in the form", "Enter your name"])
def test_no_keys_without_pressing(goal):
    assert goal_keys(goal) == []


def test_a_click_that_opens_a_dialog_ends_the_step_and_finishes_once_answered():
    from clearcote_jet.browser import Session as Real

    page = page_with(None)
    finished = []

    async def press(page_, state_, action, text=None):  # the page's click handler waits on its confirm()
        page._ca_dialog = Dialog("confirm", "Delete the address 'Office'?")
        while page._ca_dialog is not None:
            await asyncio.sleep(0.01)
        finished.append(action["label"])

    session = object.__new__(Real)
    session.check_open = lambda p: None

    async def fresh(*_a, **_k):
        return True
    session.fresh, session._act = fresh, press

    async def flow():
        await asyncio.wait_for(session.act(page, {}, {"kind": "click", "label": "Delete"}), 2)
        assert finished == [] and dialog_state(page)["text"].startswith("The page shows a confirm dialog")
        await answer_dialog(page, "accept")
        assert finished == ["Delete"] and page._ca_pending is None
    asyncio.run(flow())


def test_enter_only_after_typing_into_a_search_like_field():
    from clearcote_jet.agent import searchlike
    assert searchlike({"role": "searchbox", "action": "Site"})
    assert searchlike({"role": "textbox", "action": "Search site"})
    assert not searchlike({"role": "textbox", "action": "Current Address"})


def test_blocked_after_a_dead_link_decides_again_without_it(monkeypatch):
    link = {"id": "e1", "node": 1, "kind": "click", "role": "link", "label": "#1043"}
    menu = {"id": "e2", "node": 2, "kind": "click", "role": "button", "label": "Actions for order #1043"}
    page = state("Orders", [link, menu])
    seen = []

    async def choose(state, goal, history):
        labels = [a["label"] for a in state["actions"]]
        seen.append(labels)
        if not history:
            pick, op = link, "CLICK"
        elif len(history) == 1 and "#1043" in labels:
            pick, op = {"kind": "blocked", "label": "BLOCKED"}, "BLOCKED"  # the link went nowhere; the model gives up
        elif len(history) == 1:
            pick, op = menu, "CLICK"  # shown the page without the dead link
        else:
            pick, op = {"kind": "done", "label": "DONE"}, "DONE"
        return {"action": pick, "operation": op, "probability": 1, "confidence": 1, "alternatives": [], "usage": {},
                "latency_ms": 1}
    monkeypatch.setattr(agent, "choose", choose)
    session = Session([page])
    result = asyncio.run(agent.run(session, "Open the details of order #1043", url="https://x.test/"))
    assert [a[1] for a in session.acted] == ["#1043", "Actions for order #1043"] and result["status"] == "done"


def test_blocked_tries_the_models_best_untried_click_once(monkeypatch):
    menu = {"id": "e2", "node": 2, "kind": "click", "role": "button", "label": "Row actions for #1043"}
    blocked = {"action": {"kind": "blocked", "label": "BLOCKED"}, "operation": "BLOCKED", "probability": 0.8,
               "confidence": 1, "alternatives": [], "usage": {}, "latency_ms": 1,
               "fallback": [{"action": menu, "probability": 0.12}]}
    answers = [blocked, blocked]  # it would give up twice; the first is turned into the click, the second stands

    async def choose(state, goal, history):
        return answers.pop(0)
    monkeypatch.setattr(agent, "choose", choose)
    session = Session([state("Orders", [menu])])
    result = asyncio.run(agent.run(session, "Open the details of order #1043", url="https://x.test/"))
    assert [a[1] for a in session.acted] == ["Row actions for #1043"] and result["status"] == "blocked"


def test_a_weak_fallback_is_not_taken(monkeypatch):
    menu = {"id": "e2", "node": 2, "kind": "click", "role": "button", "label": "Newsletter"}

    async def choose(state, goal, history):
        return {"action": {"kind": "blocked", "label": "BLOCKED"}, "operation": "BLOCKED", "probability": 0.9,
                "confidence": 1, "alternatives": [], "usage": {}, "latency_ms": 1,
                "fallback": [{"action": menu, "probability": 0.01}]}
    monkeypatch.setattr(agent, "choose", choose)
    session = Session([state("Orders", [menu])])
    asyncio.run(agent.run(session, "Open the details of order #1043", url="https://x.test/"))
    assert session.acted == []


def test_goal_times():
    from clearcote_jet.agent import goal_times
    assert goal_times("Click Add Element exactly three times") == 3
    assert goal_times("Press Next 5 times") == 5
    assert goal_times("Ring twice") == 2
    assert goal_times("Add the backpack to the cart") is None


def test_done_short_of_the_count_repeats_the_step(monkeypatch):
    add = {"id": "e1", "node": 1, "kind": "click", "role": "button", "label": "Add Element"}
    ops = iter(["CLICK", "CLICK", "DONE", "DONE"])

    async def choose(state, goal, history):
        op = next(ops)
        act = add if op == "CLICK" else {"kind": "done", "label": "DONE"}
        return {"action": act, "operation": op, "probability": 1, "confidence": 1, "alternatives": [], "usage": {},
                "latency_ms": 1}
    monkeypatch.setattr(agent, "choose", choose)
    session = Session([state("Add/Remove", [add])])
    asyncio.run(agent.run(session, "Click Add Element exactly three times", url="https://x.test/"))
    assert [a[1] for a in session.acted] == ["Add Element"] * 3


def test_the_fallback_skips_a_click_already_tried_here(monkeypatch):
    link = {"id": "e1", "node": 1, "kind": "click", "role": "link", "label": "#1043"}
    menu = {"id": "e2", "node": 2, "kind": "click", "role": "button", "label": "Row actions for #1043"}
    ranked = [{"action": link, "probability": 0.3}, {"action": menu, "probability": 0.1}]
    answers = [{"action": link, "operation": "CLICK", "probability": 1, "confidence": 1, "alternatives": [],
                "usage": {}, "latency_ms": 1}] + [
        {"action": {"kind": "blocked", "label": "BLOCKED"}, "operation": "BLOCKED", "probability": 0.8, "confidence": 1,
         "alternatives": [], "usage": {}, "latency_ms": 1, "fallback": ranked}]

    async def choose(state, goal, history):
        return answers.pop(0) if len(answers) > 1 else answers[0]  # then BLOCKED for good
    monkeypatch.setattr(agent, "choose", choose)
    session = Session([state("Orders", [link, menu]), state("Orders #", [link, menu])])
    asyncio.run(agent.run(session, "Open the details of order #1043", url="https://x.test/"))
    assert [a[1] for a in session.acted] == ["#1043", "Row actions for #1043"]


def test_the_suggestion_matching_what_was_typed_is_chosen():
    from clearcote_jet.agent import _typed_suggestion
    pick = {"kind": "click", "label": "From › Amsterdam Centraal"}
    st = {"actions": [{"kind": "click", "label": "From › Amsterdam Zuid"}, pick]}
    assert _typed_suggestion({"action": "From", "text": "Amsterdam Centraal"}, st) is pick
    assert _typed_suggestion({"action": "From", "text": "Amsterdam"}, st) is None


def test_a_growing_feed_is_scrolled_further():
    from clearcote_jet.agent import _feed_grows
    down = {"id": "scroll_down", "kind": "scroll", "label": "Scroll down"}
    st = {"actions": [down]}
    assert _feed_grows([{"kind": "scroll", "grew": True}], st) is down
    assert _feed_grows([{"kind": "scroll", "grew": False}], st) is None  # it moved, but nothing new loaded
    assert _feed_grows([{"kind": "scroll", "grew": True}] * 11, st) is None
    assert _feed_grows([{"kind": "scroll", "grew": True}], {"actions": []}) is None  # at the bottom


def test_the_loop_never_clicks_something_irreversible_on_its_own(monkeypatch):
    pay = {"id": "e2", "node": 2, "kind": "click", "role": "button", "label": "Pay now"}
    blocked = {"action": {"kind": "blocked", "label": "BLOCKED"}, "operation": "BLOCKED", "probability": 0.8,
               "confidence": 1, "alternatives": [], "usage": {}, "latency_ms": 1,
               "fallback": [{"action": pay, "probability": 0.5}]}

    async def choose(state, goal, history):
        return blocked
    monkeypatch.setattr(agent, "choose", choose)
    session = Session([state("Checkout", [pay])])
    asyncio.run(agent.run(session, "Check the total", url="https://x.test/", confirm=False))
    assert session.acted == []


def test_a_count_belongs_to_the_control_it_follows():
    from clearcote_jet.agent import _short_of_count
    like = {"kind": "click", "label": "Like", "node": 1}
    st = {"actions": [like, {"kind": "click", "label": "Submit", "node": 2}]}
    hist = [{"kind": "click", "action": "Like"}]
    assert _short_of_count("Click Like twice, then click Submit", hist, st) is like
    assert _short_of_count("Click Like, then click Submit twice", hist, st) is None


def test_keys_need_the_pressing_next_to_them():
    assert goal_keys("Go to the home page and press Save") == []
    assert goal_keys("Open the Settings tab and hit Enter") == [g for g in goal_keys("hit Enter")]


def test_dialog_cancel_is_not_irreversible_and_ok_carries_the_message():
    from clearcote_jet.describe import irreversible
    acts = dialog_state(page_with(Dialog("confirm", "Delete the address 'Office'?")))["actions"]
    ok, cancel = acts[0], acts[1]
    assert irreversible(ok) and not irreversible(cancel)


# --- 2026-12-15: a goal about "this page" walked on from page to page until its budget ------------------------------

def link(i, label):
    return {"id": f"e{i}", "node": i, "kind": "click", "role": "link", "label": label}


def model_that(want, goals=None):
    """A decision model that clicks the first label of `want` offered, and is DONE when none is."""
    async def choose(state, goal, history):
        if goals is not None:
            goals.append(goal)
        labels = [a["label"] for a in state["actions"]]
        pick = next((w for w in want if w in labels), None)
        if pick is None:
            return {"action": {"kind": "done", "label": "DONE"}, "operation": "DONE", "probability": 1,
                    "confidence": 1, "alternatives": [], "usage": {}, "latency_ms": 1}
        action = next(a for a in state["actions"] if a["label"] == pick)
        return {"action": action, "operation": "CLICK", "probability": 1, "confidence": 1, "alternatives": [],
                "usage": {}, "latency_ms": 1}
    return choose


def test_the_goal_says_which_page_it_was_written_on_once_the_run_left_it(monkeypatch):
    start = state("Example Domain", [link(1, "Learn more")], url="https://example.test/")
    opened = state("Example Domains", [], url="https://iana.test/help")
    goals = []
    monkeypatch.setattr(agent, "choose", model_that(["Learn more"], goals))
    goal = "Click the link on this page and tell me the title of the page it opens."
    asyncio.run(agent.run(Session([start, opened]), goal, url="https://example.test/"))
    assert goals[0] == goal  # on the start page the goal is sent as written
    assert goals[1].startswith(goal) and "https://example.test/" in goals[1] and '"this page"' in goals[1]
    assert agent.anchored(goal, "https://example.test/", "https://example.test/#top") == goal  # same page


def test_a_click_that_retraces_a_path_is_not_taken_again(monkeypatch):
    home = lambda: state("IANA", [link(1, "Learn more."), link(2, "Contact")], url="https://iana.test/")  # noqa: E731
    about = state("About us", [link(3, "Homepage")], url="https://iana.test/about")
    contact = state("Contact us", [], url="https://iana.test/contact")
    monkeypatch.setattr(agent, "choose", model_that(["Learn more.", "Homepage", "Contact"]))
    session = Session([home(), about, home(), contact])
    result = asyncio.run(agent.run(session, "Find the contact page", url="https://iana.test/"))
    # Back home, "Learn more." would walk the same circle again: refused, so the model picks Contact.
    assert [a[1] for a in session.acted] == ["Learn more.", "Homepage", "Contact"]
    assert result["status"] == "done"


def test_a_run_whose_only_moves_retrace_a_path_is_blocked_not_out_of_budget(monkeypatch):
    home = lambda: state("IANA", [link(1, "Learn more.")], url="https://iana.test/")  # noqa: E731
    about = state("About us", [link(3, "Homepage")], url="https://iana.test/about")
    monkeypatch.setattr(agent, "choose", model_that(["Learn more.", "Homepage"]))
    session = Session([home(), about, home()])
    result = asyncio.run(agent.run(session, "Find the opening hours", url="https://iana.test/"))
    assert [a[1] for a in session.acted] == ["Learn more.", "Homepage"]
    assert result["status"] == "blocked" and "repeat a path" in str(result["detail"])


def test_clicking_the_same_control_again_on_one_page_is_no_circle():
    # "Click Add three times": the clicks stay on their page, so none of them led away from it.
    add = {"kind": "click", "label": "Add"}
    page = {"url": "https://x.test/cart"}
    history = [{"kind": "click", "action": "Add", "url": "https://x.test/cart", "led_to": "https://x.test/cart"}]
    assert not agent._retraces(add, page, history)


# --- a read-only goal BLOCKED with its answer on screen: the text model checks the page -----------------------------

def blocked_model():
    async def choose(state, goal, history):
        return {"action": {"kind": "blocked", "label": "BLOCKED"}, "operation": "BLOCKED", "probability": 1,
                "confidence": 1, "alternatives": [], "usage": {}, "latency_ms": 1}
    return choose


def test_a_blocked_run_whose_page_answers_the_goal_is_done(monkeypatch):
    seen = []

    async def answered(goal, start_url, page, history):
        seen.append((goal, start_url, page["url"]))
        return "Example Domain", {"model": "m", "latency_ms": 1, "usage": {"prompt_tokens": 100}}
    monkeypatch.setattr(agent, "choose", blocked_model())
    monkeypatch.setattr(agent, "answered", answered)
    page = state("Example Domain", [], url="https://example.test/")
    result = asyncio.run(agent.run(Session([page]), "Return the main heading of this page.", url="https://example.test/"))
    assert result["status"] == "done" and "Example Domain" in str(result["detail"])
    assert seen == [("Return the main heading of this page.", "https://example.test/", "https://example.test/")]


@pytest.mark.parametrize("reply", [(None, {"model": "m", "latency_ms": 1, "usage": {}}), (None, None)])
def test_a_blocked_run_stays_blocked_when_the_page_does_not_answer_or_there_is_no_text_model(monkeypatch, reply):
    async def answered(goal, start_url, page, history):
        return reply
    monkeypatch.setattr(agent, "choose", blocked_model())
    monkeypatch.setattr(agent, "answered", answered)
    page = state("Sign in", [], url="https://example.test/")
    result = asyncio.run(agent.run(Session([page]), "Find the opening hours", url="https://example.test/"))
    assert result["status"] == "blocked"


def test_a_failing_answer_check_keeps_the_run_blocked(monkeypatch):
    async def answered(goal, start_url, page, history):
        raise RuntimeError("HTTP 401")
    monkeypatch.setattr(agent, "choose", blocked_model())
    monkeypatch.setattr(agent, "answered", answered)
    result = asyncio.run(agent.run(Session([state("x", [], url="https://example.test/")]), "Read it",
                                   url="https://example.test/"))
    assert result["status"] == "blocked"


def do(step, same=True):
    return {"part": "p", "kind": "do", "step": step, "same": same}


def read(quote, of_step=None):
    return {"part": "r", "kind": "read", "quote": quote, "of_step": of_step}


@pytest.mark.parametrize("parts,evidence", [
    ([do(1), do(2)], "Eiffel Tower"),  # nothing to read: the title of the page the last part led to
    ([do(1), do(2, same=False)], None),  # it opened something else than the goal names
    ([do(1), do(None)], None), ([do(1), do(3)], None), ([do(True)], None), ([do("1")], None),  # no such step
    ([do(1)], None),  # step 2 went on to another page
    ([do(1), read("Gustave  Eiffel")], "Gustave  Eiffel"), ([read("**named** after")], "**named** after"),
    ([read("Stephen Sauvestre")], None), ([read(None)], None),  # a quote the page does not have
    ([do(1), read("Gustave Eiffel", of_step=2)], "Gustave Eiffel"),
    ([do(1), read("Gustave Eiffel", of_step=1)], None),  # the page to read was the one step 1 opened
    ([], None), ([{"part": "p"}], None), (None, None)])
def test_the_goal_is_done_only_when_every_part_of_it_checks_out(monkeypatch, parts, evidence):
    from clearcote_jet import model
    for k, v in (("TEXT_MODEL_API_KEY", "k"), ("TEXT_MODEL_BASE_URL", "https://llm.test/v1"), ("TEXT_MODEL", "m")):
        monkeypatch.setenv(k, v)

    async def post_json(url, key, body, headers=None):
        sent = json.loads(body["messages"][1]["content"])["steps"]
        assert [s["n"] for s in sent] == [1, 2] and sent[0]["text"] == "Eiffel Tower"
        return {"choices": [{"message": {"content": json.dumps({"parts": parts})}}], "usage": {}}
    monkeypatch.setattr(model, "post_json", post_json)
    history = [{"action": "Search", "text": "Eiffel Tower", "url": "u", "led_to": "u"},
               {"action": "Eiffel Tower", "text": None, "url": "u", "led_to": "v#top"}]
    page = {"url": "v", "title": "Eiffel Tower", "text": "Named after the engineer *Gustave Eiffel*"}
    assert asyncio.run(model.answered("Search, then open the engineer", "u", page, history))[0] == evidence


def test_the_answer_check_needs_a_text_model_and_reads_its_reply(monkeypatch):
    from clearcote_jet import model
    for k in ("TEXT_MODEL_API_KEY", "TEXT_MODEL_BASE_URL", "TEXT_MODEL"):
        monkeypatch.delenv(k, raising=False)
    page = {"url": "https://example.test/", "title": "Example Domain", "text": "# Example Domain"}
    assert asyncio.run(model.answered("Read the heading", "https://example.test/", page, [])) == (None, None)
    monkeypatch.setenv("TEXT_MODEL_API_KEY", "k")
    monkeypatch.setenv("TEXT_MODEL_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("TEXT_MODEL", "m")
    replies = iter(['{"parts": [{"kind": "read", "quote": "Example Domain"}]}',
                    '{"parts": [{"kind": "read", "quote": null}]}', '{"parts": [{"kind": "read", "quote": ""}]}',
                    "not json", '{"answered": true, "evidence": "Example Domain"}'])
    sent = []

    async def post_json(url, key, body, headers=None):
        sent.append((url, body["model"]))
        return {"choices": [{"message": {"content": next(replies)}}], "usage": {"prompt_tokens": 9}}
    monkeypatch.setattr(model, "post_json", post_json)
    results = [asyncio.run(model.answered("Read the heading", "https://example.test/", page, []))[0] for _ in range(5)]
    assert results == ["Example Domain", None, None, None, None]  # only a quote from the page counts
    assert sent[0] == ("https://llm.test/v1/chat/completions", "m")


def test_a_run_that_took_steps_is_not_checked(monkeypatch):
    asked = []

    async def answered(goal, start_url, page, history):
        asked.append(goal)
        return "About IANA", {"model": "m", "latency_ms": 1, "usage": {}}
    monkeypatch.setattr(agent, "answered", answered)
    start = state("Example Domain", [link(1, "Learn more")], url="https://example.test/")
    opened = state("About us", [], url="https://iana.test/about")
    answers = iter([("CLICK", "Learn more"), ("BLOCKED", None)])

    async def choose(state, goal, history):
        op, label = next(answers)
        action = next((a for a in state["actions"] if a["label"] == label), {"kind": op.lower(), "label": op})
        return {"action": action, "operation": op, "probability": 1, "confidence": 1, "alternatives": [],
                "usage": {}, "latency_ms": 1}
    monkeypatch.setattr(agent, "choose", choose)
    session = Session([start, opened])
    result = asyncio.run(agent.run(session, "Read the heading of the page the link opens", url="https://example.test/"))
    assert result["status"] == "blocked" and asked == []


# --- an unsure click after the right page opened: the goal may be done there already (2026-12-15) ------------------

def clicks(plan):
    """A decision model that takes the clicks of `plan` in order, each (label, probability), then says BLOCKED."""
    plan = list(plan)

    async def choose(state, goal, history):
        if not plan:
            return {"action": {"kind": "blocked", "label": "BLOCKED"}, "operation": "BLOCKED", "probability": 1,
                    "confidence": 1, "alternatives": [], "usage": {}, "latency_ms": 1}
        label, p = plan.pop(0)
        action = next(a for a in state["actions"] if a["label"] == label)
        return {"action": action, "operation": "CLICK", "probability": p, "confidence": p, "alternatives": [],
                "usage": {}, "latency_ms": 1}
    return choose


def checker(yes_on=()):
    asked = []

    async def answered(goal, start_url, page, history):
        asked.append(page["url"])
        if page["url"] in yes_on:
            return "Example Domains", {"model": "m", "latency_ms": 1, "usage": {}}
        return None, {"model": "m", "latency_ms": 1, "usage": {}}
    return asked, answered


def test_an_unsure_click_off_a_page_that_answers_the_goal_is_not_taken(monkeypatch):
    start = state("Example Domain", [link(1, "Learn more")], url="https://example.test/")
    help_page = state("Example Domains", [link(2, "Homepage")], url="https://iana.test/help")
    asked, answered = checker(yes_on={"https://iana.test/help"})
    monkeypatch.setattr(agent, "choose", clicks([("Learn more", 1.0), ("Homepage", 0.04)]))
    monkeypatch.setattr(agent, "answered", answered)
    session = Session([start, help_page])
    goal = "Click the Learn more link and read the heading of the page it opens."
    result = asyncio.run(agent.run(session, goal, url="https://example.test/"))
    assert [a[1] for a in session.acted] == ["Learn more"]  # Homepage never clicked
    assert result["status"] == "done" and "Example Domains" in str(result["detail"])
    assert asked == ["https://iana.test/help"]  # the sure click on the start page was not checked


def test_an_unsure_click_goes_ahead_when_the_page_does_not_answer_and_a_page_is_checked_once(monkeypatch):
    home = state("Shop", [link(1, "Menu"), link(2, "Hours")], url="https://shop.test/")
    menu_open = state("Shop menu", [link(1, "Menu"), link(2, "Hours")], url="https://shop.test/")
    hours = state("Open 9-17", [], url="https://shop.test/hours")
    asked, answered = checker()
    monkeypatch.setattr(agent, "choose", clicks([("Menu", 0.3), ("Hours", 0.4)]))
    monkeypatch.setattr(agent, "answered", answered)
    session = Session([home, menu_open, hours])
    asyncio.run(agent.run(session, "Find the opening hours", url="https://shop.test/"))
    assert [a[1] for a in session.acted] == ["Menu", "Hours"]
    assert asked == ["https://shop.test/"]  # the second unsure click on the same page asks nothing


def test_answer_checks_before_unsure_clicks_are_capped(monkeypatch):
    pages = [state(f"Page {i}", [link(i, f"Next {i}")], url=f"https://x.test/{i}") for i in range(6)]
    asked, answered = checker()
    monkeypatch.setattr(agent, "choose", clicks([(f"Next {i}", 0.1) for i in range(5)]))
    monkeypatch.setattr(agent, "answered", answered)
    asyncio.run(agent.run(Session(pages), "Read the last page", url="https://x.test/0"))
    assert len(asked) == agent.MAX_ANSWER_CHECKS


def test_the_answer_check_reads_the_page_without_its_menus():
    from clearcote_jet.model import readable
    md = ("- [Domains](https://x.test/domains)\n- [About](https://x.test/about)\n\n# Example Domains\n\n"
          "A number of domains are kept for [documentation](https://x.test/doc).\n\n- [RFC 6761](https://x.test/r) (RFC)\n"
          "-\n\n\n\nLast revised.")
    assert readable(md) == "# Example Domains\n\nA number of domains are kept for documentation.\n\nLast revised."
