"""End-to-end check of buttons and list options built from web components, on real Clearcote (no model calls): their
words come through slots and nested shadow roots. They are offered by name, pressed for real, and a covered one is not."""

import asyncio
import shutil
import sys
import tempfile

from clearcote_jet.browser import Session

PAGE = """<body style="font:16px sans-serif"><my-b>Plan</my-b><br><my-b><span>Options</span></my-b><br>
<div role=option tabindex=0 style="width:200px"><my-i></my-i></div>
<my-b style="position:absolute;left:10px;top:255px">Hidden one</my-b>
<div style="position:fixed;left:0;top:250px;width:400px;height:60px;background:#ccc">cover</div>
<script>
customElements.define('my-b', class extends HTMLElement { constructor() { super(); this.attachShadow({mode: 'open'}).innerHTML =
  '<style>button{padding:10px 40px}</style><button onclick="document.title=this.getRootNode().host.textContent">' +
  '<span><slot></slot></span></button>'; } });
customElements.define('my-i', class extends HTMLElement { constructor() { super(); this.attachShadow({mode: 'open'}).innerHTML =
  '<style>p{margin:4px}</style><p>Utrecht Centraal</p>'; } });
</script>"""


async def main():
    profile, failures = tempfile.mkdtemp(prefix="jet-components-"), []
    session = await Session.launch(profile=profile, headless=True, geoip=False)
    try:
        page = await session.new_tab("about:blank")
        await page.set_content(PAGE)
        state = await session.observe(page)
        names = {(a.get("role"), a["label"]) for a in state["actions"]}
        for want in (("button", "Plan"), ("button", "Options"), ("option", "Utrecht Centraal")):
            if want not in names:
                failures.append(f"not offered: {want}")
        if ("button", "Hidden one") in names:
            failures.append("a covered button is offered")
        for label in ("Plan", "Options"):
            state = await session.observe(page)
            await session.act(page, state, next(a for a in state["actions"] if a["label"] == label))
            if await page.title() != label:
                failures.append(f"not pressed: {label}")
    finally:
        await session.close()
        shutil.rmtree(profile, ignore_errors=True)
    print("\n".join(failures) or "components: ok")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
