"""A calendar's days say their month, and its wordless arrows say which way they go; other number grids stay as they are.

Run: python tests/e2e/check_calendar.py (a real browser, no model)"""
import asyncio
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from clearcote_jet.browser import Session  # noqa: E402

CSS = "<style>.m{display:inline-block;width:330px;vertical-align:top}.h{display:flex;justify-content:space-between}.g button{width:40px}</style>"
ICON = "<svg width=16 height=16><path d='M0 0L9 9'/></svg>"


def month(title, days, left="", right="", name=lambda d: ""):
    cells = "".join(f"<button {name(d)}>{d}</button>" for d in range(1, days + 1))
    return f"<div class=m><div class=h><span>{left}</span><b>{title}</b><span>{right}</span></div><div class=g>{cells}</div></div>"


def arrow(label):
    return f"<button aria-label='{label}'>{ICON}</button>"


CASES = {
    # page: (labels that must be there, labels that must not)
    "two": ("<div>" + month("januari 2027", 31, left=arrow("december")) + month("februari 2027", 28, right=arrow("maart")) + "</div>"
            "<button aria-label='right arrow'>" + ICON + "</button>",
            ["12 (januari 2027)", "12 (februari 2027)", "Calendar: next month (now showing januari 2027 and februari 2027)",
             "Calendar: previous month (now showing januari 2027 and februari 2027)", "right arrow"], ["12"]),
    "cookies": ("<div style='position:fixed;left:40px;right:40px;bottom:32px;height:150px;background:#000;color:#fff'>Cookies "
                "<button>Decline</button></div><div style='height:480px'></div>" + month("April 2027", 30) + "<div style='height:1500px'></div>",
                ["30 (April 2027)", "Decline"], []),
    "named": (month("April 2027", 30, left=arrow("Previous"), right=arrow("Next month"), name=lambda d: f"aria-label='April {d}, 2027'"),
              ["April 12, 2027", "Next month", "Previous"], ["12 (April 2027)"]),
    "numbers": ("<h2>Pick a number</h2><div class=g>" + "".join(f"<button>{d}</button>" for d in range(1, 50)) + "</div><p>Draw of May 2027</p>",
                ["12", "49"], []),
    "sizes": ("<h2>Shoes 2027</h2><div><button>5</button><button>6</button><button>7</button><button>8</button><button>9</button>"
              "<button>10</button><button>11</button></div>", ["7"], []),
}


async def main():
    bad = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        session = await Session.launch(profile=folder, headless=True, humanize=True, geoip=False)
        page = await session.new_tab("about:blank")
        for name, (body, there, gone) in CASES.items():
            await page.set_content(CSS + body)
            labels = [a["label"] for a in (await session.observe(page))["actions"]]
            wrong = [x for x in there if x not in labels] + ["not " + x for x in gone if x in labels]
            bad += bool(wrong)
            print("FAIL" if wrong else "ok  ", name, wrong)
        await session.close()
    return bad


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
