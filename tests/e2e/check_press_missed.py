"""A pop-up that appears while the mouse button is held down takes the click: the press must be known to have missed.

Run: python tests/e2e/check_press_missed.py (a real browser, no model)"""
import asyncio
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from clearcote_jet.browser import Session  # noqa: E402

PAGE = """<title>Shop</title><h1>Shoes</h1><button id=a>42</button> <button id=b>43</button> <a id=c href="#x">Size guide</a><p id=o></p>
<div id=ov style="display:none;position:fixed;inset:0;background:#fff"><button id=x>Close</button></div><script>
const $ = i => document.getElementById(i), log = t => $('o').textContent += t + ' ';
$('a').onclick = () => log('42'); $('a').onmousedown = () => setTimeout(() => $('ov').style.display = 'block', 15);
$('b').onclick = () => { log('43'); $('ov').style.display = 'block'; }; $('x').onclick = () => $('ov').style.display = 'none';
</script>"""


async def main():
    bad = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        session = await Session.launch(profile=folder, headless=True, humanize=True, geoip=False)
        page = await session.new_tab("about:blank")
        await page.route("http://shop.test/", lambda r: r.fulfill(content_type="text/html", body=PAGE))
        await page.goto("http://shop.test/")
        # the pop-up during the press / one the click itself opens / its close button / a plain link
        for label, missed in (("42", True), ("Close", False), ("43", False), ("Close", False), ("Size guide", False)):
            state = await session.observe(page)
            action = next(a for a in state["actions"] if a["kind"] == "click" and a["label"] == label)
            await session.act(page, state, action)
            ok = session.missed is missed
            bad += not ok
            print("ok  " if ok else "FAIL", label, "missed" if session.missed else "pressed", await page.inner_text("#o"))
        await session.close()
    return bad


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
