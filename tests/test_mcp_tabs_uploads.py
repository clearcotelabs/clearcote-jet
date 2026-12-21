# ruff: noqa: F811  (the session fixture is imported from test_mcp and named as a parameter)
"""The MCP additions for what a job-application app needs (Dmitry's table, 2026-12-21): going back and forward,
clicks with modifier keys, tabs the site opens, uploads (also behind a styled button or in a frame, never from outside
the upload folder), a JSON snapshot, and a clear answer when no model key is set. Scripted session, no browser."""

import asyncio
import json

import pytest

from clearcote_jet import agent, mcp_server, model
from test_mcp import Page, opened, run, session  # noqa: F401  (session is a fixture)


class Keyboard:
    def __init__(self):
        self.log = []

    async def down(self, key):
        self.log.append(("down", key))

    async def up(self, key):
        self.log.append(("up", key))


class HistoryPage(Page):
    """A tab with a history: back.html <- page2.html (the current one)."""

    def __init__(self, url):
        super().__init__(url)
        self.keyboard = Keyboard()
        self.back, self.forward = ["https://jobs.example/back.html"], []

    async def go_back(self, wait_until=None):
        if not self.back:
            return None
        self.forward.append(self.url)
        self.url = self.back.pop()
        return object()

    async def go_forward(self, wait_until=None):
        if not self.forward:
            return None
        self.back.append(self.url)
        self.url = self.forward.pop()
        return object()


@pytest.fixture
def tab(session, monkeypatch):  # noqa: F811
    async def new_tab(url):
        return HistoryPage(url)
    monkeypatch.setattr(session, "new_tab", new_tab)
    opened("https://jobs.example/page2.html")
    return mcp_server.browser.tabs["t1"].page


# --- back and forward ----------------------------------------------------------------------------------------------

def test_go_back_and_forward_move_through_the_tab_history(session, tab):
    out = asyncio.run(mcp_server.act("t1", op="go_back"))
    assert "status: done" in out and "did: GO_BACK" in out and "url: https://jobs.example/back.html" in out
    out = asyncio.run(mcp_server.act("t1", op="GO_FORWARD"))
    assert "did: GO_FORWARD" in out and "url: https://jobs.example/page2.html" in out
    assert session.acts == []  # no element was touched


def test_go_back_with_no_history_does_nothing_and_says_so(session, tab):
    tab.back = []
    out = asyncio.run(mcp_server.act("t1", op="GO_BACK"))
    assert out.startswith("status: not_done (no page to go back to in this tab)")


# --- modifier keys -------------------------------------------------------------------------------------------------

def test_a_click_holds_the_modifier_keys_and_lets_go_after(session, tab):
    out = asyncio.run(mcp_server.act("t1", op="CLICK", target=2, modifiers=["ctrl", "Shift", "control"]))
    assert tab.keyboard.log == [("down", "Control"), ("down", "Shift"), ("up", "Shift"), ("up", "Control")]
    assert session.acts == [("click", 2, "", None)] and "holding Control+Shift" in out


def test_the_keys_are_let_go_when_the_click_fails(session, tab):
    session.stale = True
    out = asyncio.run(mcp_server.act("t1", op="CLICK", target=2, modifiers=["Meta"]))
    assert "status: stale" in out and tab.keyboard.log == [("down", "Meta"), ("up", "Meta")]


@pytest.mark.parametrize("kw,says", [
    ({"op": "CLICK", "target": 2, "modifiers": ["Hyper"]}, "unknown modifier 'Hyper'"),
    ({"op": "TYPE_TEXT", "target": 1, "text": "x", "modifiers": ["Shift"]}, "modifiers go with a CLICK"),
])
def test_wrong_modifiers_are_refused_before_anything_happens(session, tab, kw, says):
    out = asyncio.run(mcp_server.act("t1", **kw))
    assert out.startswith("status: error") and says in out
    assert session.acts == [] and tab.keyboard.log == []


# --- tabs the site opens -------------------------------------------------------------------------------------------

def test_a_tab_the_page_opens_during_a_call_gets_an_id_and_is_named(session, tab, monkeypatch):
    popup = HistoryPage("https://jobs.example/detail.html")
    adopted = []
    monkeypatch.setattr(session, "adopt", lambda page: adopted.append(page) or page, raising=False)
    real_act = session.act

    async def click_opens_a_tab(page, state, action, text=None):
        await real_act(page, state, action, text)
        mcp_server.browser._page_opened(session, popup)
    monkeypatch.setattr(session, "act", click_opens_a_tab)

    async def go():
        clicked = await mcp_server.act("t1", op="CLICK", target=2)
        return clicked, await mcp_server.list_tabs(), await mcp_server.snapshot(tab_id="t2")
    clicked, tabs, view = asyncio.run(go())
    assert "new tab opened by the page: t2 (url: https://jobs.example/detail.html)" in clicked
    assert adopted == [popup] and mcp_server.browser.tabs["t2"].opened_by_page
    assert tabs.splitlines() == ["t1: url: https://jobs.example/page2.html",
                                 "t2: url: https://jobs.example/detail.html (opened by the page)"]
    assert "tab_id: t2" in view and "new tab opened" not in view  # named once


def test_a_tab_opened_while_no_call_runs_stays_the_persons_own(session, tab, monkeypatch):
    monkeypatch.setattr(session, "adopt", lambda page: page, raising=False)
    mcp_server.browser._page_opened(session, HistoryPage("https://mail.example/inbox"))
    assert set(mcp_server.browser.tabs) == {"t1"} and mcp_server.browser.opened == []


def test_jets_own_new_tab_is_not_taken_for_one_the_page_opened(session, monkeypatch):
    monkeypatch.setattr(session, "adopt", lambda page: page, raising=False)
    made = HistoryPage("https://jobs.example/")

    async def new_tab(url):
        mcp_server.browser._page_opened(session, made)  # the context's "page" event fires inside new_page()
        await asyncio.sleep(0.1)
        return made
    monkeypatch.setattr(session, "new_tab", new_tab)
    out = opened("https://jobs.example/")
    assert set(mcp_server.browser.tabs) == {"t1"} and "new tab opened" not in out


# --- uploads -------------------------------------------------------------------------------------------------------

class Chooser:
    def __init__(self, multiple=False):
        self.multiple, self.files = multiple, None

    def is_multiple(self):
        return self.multiple

    async def set_files(self, paths):
        self.files = paths


@pytest.fixture
def uploads(session, tab, tmp_path, monkeypatch):
    folder = tmp_path / "uploads"
    folder.mkdir()
    for name in ("resume-a.pdf", "resume-b.pdf", "letter.pdf"):
        (folder / name).write_bytes(b"%PDF-1.4")
    (tmp_path / "secret.txt").write_text("not for sites")
    monkeypatch.setenv("CLEARCOTE_JET_UPLOAD_DIR", str(folder))
    fields = [{"handle": "h1", "label": "Résumé (PDF)", "files": [], "accept": ".pdf", "multiple": False,
               "disabled": False, "frame": None}]
    put = []

    async def file_fields(page):
        return fields

    async def set_files(field, paths):
        put.append((field["handle"], [p.rsplit("\\", 1)[-1].rsplit("/", 1)[-1] for p in paths]))
        field["files"] = [p.rsplit("\\", 1)[-1].rsplit("/", 1)[-1] for p in paths]
    monkeypatch.setattr(session, "file_fields", file_fields, raising=False)
    monkeypatch.setattr(session, "set_files", set_files, raising=False)
    return folder, fields, put


def test_the_snapshot_lists_file_fields_apart_from_the_act_targets(uploads):
    out = asyncio.run(mcp_server.snapshot(tab_id="t1"))
    assert "file fields (fill with upload; f-numbers are not act targets):" in out
    assert "[f1] <untrusted_page_content>Résumé (PDF)</untrusted_page_content> files=none" in out


def test_upload_fills_the_only_field_and_a_second_upload_replaces_it(uploads):
    _, fields, put = uploads
    out = asyncio.run(mcp_server.upload("t1", ["resume-a.pdf"]))
    assert "status: done" in out and "did: put resume-a.pdf in file field f1" in out
    out = asyncio.run(mcp_server.upload("t1", ["resume-b.pdf"]))
    assert put == [("h1", ["resume-a.pdf"]), ("h1", ["resume-b.pdf"])]
    assert "files=<untrusted_page_content>resume-b.pdf</untrusted_page_content>" in out
    asyncio.run(mcp_server.upload("t1", []))
    assert put[-1] == ("h1", []) and fields[0]["files"] == []


@pytest.mark.parametrize("given", ["../secret.txt", "SECRET", "sub/../../secret.txt"])
def test_files_outside_the_upload_folder_are_refused(uploads, given):
    folder, _, put = uploads
    path = str(folder.parent / "secret.txt") if given == "SECRET" else given
    out = asyncio.run(mcp_server.upload("t1", [path]))
    assert out.startswith("status: error") and "outside the upload folder" in out and put == []


def test_a_missing_file_or_folder_is_named(uploads, monkeypatch, tmp_path):
    assert "no file 'nope.pdf' in the upload folder" in asyncio.run(mcp_server.upload("t1", ["nope.pdf"]))
    monkeypatch.setenv("CLEARCOTE_JET_UPLOAD_DIR", str(tmp_path / "none"))
    assert "does not exist" in asyncio.run(mcp_server.upload("t1", ["resume-a.pdf"]))


def test_with_several_fields_the_field_is_named_by_number_or_label(uploads):
    _, fields, put = uploads
    fields.append({"handle": "h2", "label": "Cover letter", "files": [], "accept": None, "multiple": True,
                   "disabled": False, "frame": "https://forms.example/apply"})
    out = asyncio.run(mcp_server.upload("t1", ["letter.pdf"]))
    assert "2 file fields: say which with field" in out and put == []
    asyncio.run(mcp_server.upload("t1", ["letter.pdf"], field="cover"))
    asyncio.run(mcp_server.upload("t1", ["resume-a.pdf"], field="f1"))
    assert put == [("h2", ["letter.pdf"]), ("h1", ["resume-a.pdf"])]
    out = asyncio.run(mcp_server.upload("t1", ["resume-a.pdf", "resume-b.pdf"], field=1))
    assert "file field f1 takes one file" in out
    out = asyncio.run(mcp_server.snapshot(tab_id="t1"))
    assert "multiple in frame <untrusted_page_content>https://forms.example/apply" in out


def test_a_file_picker_the_page_opened_is_answered_first(uploads, tab):
    _, _, put = uploads
    tab._ca_chooser = Chooser()
    assert "waits for a file: answer it with upload" in asyncio.run(mcp_server.snapshot(tab_id="t1"))
    out = asyncio.run(mcp_server.upload("t1", ["resume-a.pdf"]))
    assert "did: put resume-a.pdf in the file picker the page opened" in out and put == []
    assert tab._ca_chooser is None and "waits for a file" not in out


# --- JSON snapshot -------------------------------------------------------------------------------------------------

def test_snapshot_as_json_carries_the_same_view_as_data(uploads):
    out = asyncio.run(mcp_server.snapshot(tab_id="t1", format="json"))
    assert out.startswith("{"), out
    v = json.loads(out)
    assert v["tab_id"] == "t1" and v["url"] == "https://jobs.example/page2.html" and "untrusted" in v
    assert {"index": "2", "role": "button", "label": "Send request", "operations": ["CLICK"]} in v["elements"]
    combo = next(e for e in v["elements"] if e["role"] == "combobox")
    assert combo["options"] == [{"index": "3:1", "label": "Harbour branch"}, {"index": "3:2", "label": "Airport kiosk"}]
    assert v["file_fields"][0]["id"] == "f1" and "GO_BACK" in v["operations"] and v["file_picker_open"] is False
    assert asyncio.run(mcp_server.snapshot(tab_id="t1", format="xml")).startswith("status: error (format is text")


# --- no model key --------------------------------------------------------------------------------------------------

def test_an_instruction_without_a_model_key_says_what_is_missing(session, tab, monkeypatch):
    monkeypatch.setattr(agent, "choose", model.choose)
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    out = asyncio.run(mcp_server.act("t1", instruction="click Send request"))
    assert out.startswith("status: error (no decision model key: set TYPESAFE_API_KEY")
    assert "KeyError" not in out and session.acts == []
