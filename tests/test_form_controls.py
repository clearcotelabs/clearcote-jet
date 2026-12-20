"""Form controls a snapshot used to leave out, through the real snapshot.js and executor in Playwright's own Chromium:
radios and checkboxes a site draws itself over a hidden native input, and native date and time fields. No Clearcote, no
network, no model calls. Skipped where no Chromium is installed, see conftest.py."""

import asyncio
from datetime import date

import pytest

from clearcote_jet.browser import Session
from clearcote_jet.dates import field_value
from clearcote_jet.model import NeedsInput, field_context

# How real sites hide the native input: transparent over the drawn one (GOV.UK), clipped to a pixel (Bootstrap's
# visually-hidden), not rendered at all, and inside its label. "Gone" has no visible label: nobody can use it.
FORM = """<!doctype html><title>Form</title><style>.row{position:relative;height:48px;margin:4px}
  .clear{position:absolute;width:44px;height:44px;opacity:0;z-index:1;margin:0}.clear+label{padding:12px 12px 12px 56px}
  .clip{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);margin:-1px}</style>
<div class=row><input class=clear type=radio name=r id=yes><label for=yes>Yes</label></div>
<div class=row><input class=clear type=radio name=r id=no><label for=no>No</label></div>
<div class=row><input class=clip type=checkbox id=chair><label for=chair>High chair</label></div>
<div class=row><label><input type=checkbox id=news style="display:none"><span>Newsletter</span></label></div>
<div class=row><input class=clip type=checkbox id=terms>
  <label for=terms><a href="#terms" style="display:inline-block;width:20px">T</a> I accept the terms and the rest</label></div>
<div class=row><input type=checkbox id=plain><label for=plain>Plain</label></div>
<div class=row><input class=clear type=checkbox id=lang aria-label="188 languages">
  <label for=lang aria-hidden=true>188 languages</label></div>
<input type=checkbox id=gone style="display:none"><label for=gone style="display:none">Gone</label>
<label>Day <input type=date id=day></label><label>At <input type=time id=at></label>
<label>Both <input type=datetime-local id=both></label><label>Month <input type=month id=month></label>
<label>Locked <input type=date id=locked readonly value="2026-01-01"></label>
<script>window.log=[];for (const t of ['input','change']) document.addEventListener(t,e=>log.push([t,e.target.id]))</script>"""


async def on_form(chromium, work, html=FORM, **context):
    async with chromium() as browser:
        session = Session(await browser.new_context(**context), humanize=False)
        page = await session.new_tab()
        await page.set_content(html)
        return await work(session, page)


def find(state, label, kind=None):
    return next(a for a in state["actions"] if a["label"] == label and kind in (None, a["kind"]))


@pytest.mark.parametrize("label,ident", [("Yes", "yes"), ("No", "no"), ("High chair", "chair"), ("Newsletter", "news"),
                                         ("T I accept the terms and the rest", "terms"), ("188 languages", "lang"),
                                         ("Plain", "plain")])
def test_a_radio_or_checkbox_the_site_draws_itself_is_offered_and_clicked(chromium, label, ident):
    async def work(session, page):
        state = await session.observe(page)
        control = find(state, label)
        assert control["checked"] == "false"
        assert sum(a["label"] == label for a in state["actions"]) == 1  # not again as its label or drawn box
        await session.act(page, state, control)
        assert await page.evaluate("id => document.getElementById(id).checked", ident)
        assert find(await session.observe(page), label)["checked"] == "true"
        assert "#terms" not in page.url  # the link inside the label was not what got clicked
    asyncio.run(on_form(chromium, work))


def test_a_hidden_checkbox_with_no_visible_label_stays_out(chromium):
    async def work(session, page):
        assert "Gone" not in [a["label"] for a in (await session.observe(page))["actions"]]
    asyncio.run(on_form(chromium, work))


def test_a_drawn_radio_under_an_overlay_stays_out(chromium):
    async def work(session, page):
        assert "Yes" not in [a["label"] for a in (await session.observe(page))["actions"]]
    cover = "<div style='position:fixed;inset:0;background:#fff;z-index:9'>Wait</div>"
    asyncio.run(on_form(chromium, work, FORM + cover))


@pytest.mark.parametrize("locale", ["en-US", "nl-NL"])
def test_date_and_time_fields_are_filled_from_plain_words(chromium, locale):
    async def work(session, page):
        for label, ident, text, value in (("Day", "day", "14 February 2027", "2027-02-14"),
                                          ("At", "at", "7:30 pm", "19:30"),
                                          ("Both", "both", "14 February 2027 at 19:30", "2027-02-14T19:30"),
                                          ("Month", "month", "February 2027", "2027-02")):
            state = await session.observe(page)
            control = find(state, label)
            assert (control["kind"], control["role"]) == ("fill", "datefield")
            await session.act(page, state, control, text)
            assert await page.evaluate("id => document.getElementById(id).value", ident) == value
            assert find(await session.observe(page), label)["value"] == value  # the model sees it is filled
        assert [e for e in await page.evaluate("log") if e[1] == "day"] == [["input", "day"], ["change", "day"]]
    asyncio.run(on_form(chromium, work, locale=locale))


def test_a_date_that_cannot_be_read_is_asked_for_and_a_read_only_field_is_left(chromium):
    async def work(session, page):
        state = await session.observe(page)
        with pytest.raises(NeedsInput):
            await session.act(page, state, find(state, "Day"), "next week sometime")
        assert await page.evaluate("document.getElementById('day').value") == ""
        assert not [a for a in state["actions"] if a["label"] == "Locked" and a["kind"] == "fill"]
    asyncio.run(on_form(chromium, work))


def test_the_text_model_is_told_the_format_of_a_date_field():
    page = {"title": "", "text": ""}
    action = {"kind": "fill", "label": "Day", "role": "datefield", "value": "", "date": "date"}
    assert field_context("g", action, page, [])["field"]["format"] == "YYYY-MM-DD"
    assert "format" not in field_context("g", {**action, "role": "textbox", "date": None}, page, [])["field"]


TODAY = date(2026, 12, 20)


@pytest.mark.parametrize("kind,text,value", [
    ("date", "2027-02-14", "2027-02-14"), ("date", "14 February 2027", "2027-02-14"),
    ("date", "February 14th, 2027", "2027-02-14"), ("date", "the 1st of March 2027", "2027-03-01"),
    ("date", "14 februari 2027", "2027-02-14"), ("date", "3. Dezember 2027", "2027-12-03"),
    ("date", "14 juillet 2027", "2027-07-14"), ("date", "5 de mayo de 2027", "2027-05-05"),
    ("date", "14-02-2027", "2027-02-14"), ("date", "03/04/2027", "2027-04-03"),
    ("date", "14 February", "2027-02-14"), ("date", "24 December", "2026-12-24"), ("date", "tomorrow", "2026-12-21"),
    ("date", "31 February 2027", None), ("date", "4 people", None), ("date", "", None), ("date", "soon", None),
    ("time", "19:30", "19:30"), ("time", "7:30 pm", "19:30"), ("time", "7pm", "19:00"), ("time", "12 a.m.", "00:00"),
    ("time", "9.15", "09:15"), ("time", "25:00", None), ("time", "evening", None),
    ("datetime-local", "2027-02-14T19:30", "2027-02-14T19:30"),
    ("datetime-local", "February 14, 2027 at 7:30 PM", "2027-02-14T19:30"),
    ("datetime-local", "14.02.2027 19:30", "2027-02-14T19:30"), ("datetime-local", "14 February 2027", None),
    ("month", "2027-02", "2027-02"), ("month", "February 2027", "2027-02"), ("month", "14 February 2027", "2027-02"),
])
def test_what_a_date_or_time_field_stores(kind, text, value):
    assert field_value(kind, text, today=TODAY) == value


def test_a_date_that_reads_two_ways_follows_the_browsers_language():
    assert field_value("date", "03/04/2027", month_first=True) == "2027-03-04"
    assert field_value("date", "14/02/2027", month_first=True) == "2027-02-14"  # only one way to read it
