<div align="center">

<img src="docs/assets/readme-banner.png" alt="Clearcote Jet: say what you want done, Jet does it, next to Clyde the chameleon" width="100%" />

# Clearcote Jet

**Say what you want done. Jet does it.**

[![CI](https://img.shields.io/github/actions/workflow/status/clearcotelabs/clearcote-jet/ci.yml?branch=main&label=tests&style=flat-square&labelColor=0d0f14&color=12b9ad)](https://github.com/clearcotelabs/clearcote-jet/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-12b9ad?logo=python&logoColor=white&style=flat-square&labelColor=0d0f14&color=12b9ad)](pyproject.toml)
[![MCP server](https://img.shields.io/badge/MCP-server-12b9ad?style=flat-square&labelColor=0d0f14&color=12b9ad)](#as-a-tool-for-your-ai-assistant-mcp)
[![License](https://img.shields.io/badge/license-MIT-12b9ad?style=flat-square&labelColor=0d0f14&color=12b9ad)](LICENSE)
[![Discord](https://img.shields.io/badge/Discord-join-12b9ad?logo=discord&logoColor=white&style=flat-square&labelColor=0d0f14&color=12b9ad)](https://discord.gg/WxvCjAnXZm)

[Website](https://www.clearcotelabs.com/?utm_source=github&utm_medium=readme&utm_content=hero-nav) · [Docs](https://www.clearcotelabs.com/docs?utm_source=github&utm_medium=readme&utm_content=hero-nav) · [Pricing](https://www.clearcotelabs.com/pricing?utm_source=github&utm_medium=readme&utm_content=hero-nav) · [Discord](https://discord.gg/WxvCjAnXZm)

</div>

<img src="docs/assets/how-it-helps.gif" alt="Someone asks when the next public holiday is. Jet declines the cookies, searches, opens the first result and answers: 25 December. The steps are saved, so the same task runs again without a model." width="100%" />

**Tell it what you want done on a website. Jet reads the page, picks the next step in about a quarter of a second,
does it with a real mouse and keyboard in [Clearcote](https://clearcotelabs.com), and hands you the answer.**

![Three live Jet runs: a cookie banner, a search, a documentation lookup and a version switch](docs/demo.gif)

*Three live runs, recorded in real time; the captions are added afterwards from each run's log. Every step shows what
Jet did, how sure it was, and how long it took to decide. [Watch the MP4](docs/demo.mp4).*

## Why use it

- **Fast.** Each decision took 235 to 473 ms in our runs. Most of a run is the browser, not the thinking.
- **Cheap.** A finished task averaged 17,973 input tokens: about **$0.0008, or $0.76 per 1,000 tasks**.
- **Learned once, then free.** A task that worked is saved as a skill: the same goal from the same page then runs
  again with **no model calls** (24 of 24 replays in our runs), and where the page has changed, the agent takes over for
  that part and saves it again.
- **You can see why.** Every step comes with the probability behind it and the options it passed over, so a shaky
  step stands out.
- **It uses the page like a person.** Curved mouse paths, key-by-key typing, dropdowns picked from the open list, and
  a cookie banner is just another thing to click (it declines when it can).
- **One loop for every site.** There is no per-site code: the same loop looks at the page again after every step.

## Try it in two minutes

```bash
pip install clearcote-jet
export TYPESAFE_API_KEY=...    # or OPENROUTER_API_KEY; in PowerShell: $env:TYPESAFE_API_KEY="..."
clearcote-jet run --url https://www.gov.uk/ --goal "Find the next bank holiday in England and Wales"
```

Or with the examples, from the source:

```bash
git clone https://github.com/clearcotelabs/clearcote-jet && cd clearcote-jet
pip install -e .
cp .env.example .env          # add TYPESAFE_API_KEY, or OPENROUTER_API_KEY
python examples/run_task.py   # watch it find the next UK bank holiday, cursor drawn
```

The newest code, before it is on PyPI: `pip install git+https://github.com/clearcotelabs/clearcote-jet`.

## What it did in our runs

Live, in a visible Clearcote window, 29 September 2026:

| Task | Result | Steps | Decisions | Time | Input tokens | Cost |
|---|---|---|---|---|---|---|
| GOV.UK: find the next bank holiday in England and Wales | done: 25 December | 4 | 5 | 14.8 s | 13,654 | $0.0006 |
| Python docs: search `asyncio.gather` and open its entry | done | 3 | 4 | 10.9 s | 29,048 | $0.0012 |
| Python docs: switch the page to version 3.12 | done | 1 | 2 | 4.4 s | 19,349 | $0.0008 |
| Hacker News: open the top story's comments | done | 1 | 2 | 2.7 s | 29,877 | $0.0013 |
| RFC 9110: jump to the section on 404 Not Found | stopped at the 60-step cap | 60 | 60 | 92.3 s | 368,958 | $0.0155 |

The last row is a failure we kept on purpose: on a very long document it scrolled instead of using the table of
contents. Jet now jumps to a section the goal names: on the same page it goes straight to "404 Not Found" in one step
(13,793 input tokens, $0.0006, in 3 of 3 runs on 2 October 2026). For a goal that names no place it still scrolls, and
stops after 12 scrolls in a row.

A GOV.UK run, step by step:

```text
1. click  "Reject additional cookies"   p=0.85   decided in 361 ms
2. type   "next bank holiday" into "Search"   p=1.00
3. click  "Search GOV.UK"   p=0.93
4. click  "UK bank holidays"   p=0.99
done · 4 actions · 5 decisions · 14.8 s · 13,654 input tokens ≈ $0.0006
```

## What it costs

- **Decision model:** $0.042 per million input tokens; output tokens are free. That is the published rate on
  29 September 2026; set `CLEARCOTE_JET_USD_PER_MTOK` if yours differs.
- **Measured** (seven everyday tasks, three runs each, 2 October 2026): 10,372 to 30,031 input tokens per finished
  task, so $0.0004 to $0.0013, about a quarter fewer than before that day's request trimming. **A replayed skill: 0.**
- **Not included:** your [Clearcote](https://clearcotelabs.com) licence, and an optional text model, which bills with its
  own provider.
- **Your own runs:** every result carries `usage` (tokens, requests, `estimated_usd`), and
  `python examples/estimate_cost.py` totals everything in `runs/` and projects the cost per 1,000 tasks.

## Learned once, replayed for free

The first time a goal finishes from a start page, Jet saves how it did it as a **skill**: each step with how to find its
control again (role, label, and its place among controls labelled alike; numbers in a label may change, so "87
comments" is found again as "213 comments"), how the run ended, and how the page's list of results is read. The next
time the same goal is run from the same page, Jet replays the skill with **no model calls**. A cookie banner that
doesn't show again is skipped. If the page has changed (a button renamed, a step that is gone, an ending that doesn't
match), the agent takes over from that point, decides only what changed, and saves the skill again.

A replay acts on what the goal names, or hands over to the model. "Remove Pieter Jansen" finds Pieter's row wherever it
is now, and removes nobody when he is no longer listed. "Cancel order #1042" never takes the button of #1043. A switch
that is already on stays on. What a goal picks by rank ("the newest", "the cheapest") is chosen again by the model every
time. A click that can't be taken back and was learned before 0.5.7 is learned once more.

If the results came from a JSON request, the skill keeps that request too, and a replay reads the rows with it from
inside the page, without clicking at all.

| 2 October 2026, 8 tasks × 3 runs | Worked out step by step | Replayed |
|---|---|---|
| Passed | 21 of 24 | 24 of 24 |
| Model requests per task | 5.6 | 0 |
| Input tokens per task | 17,450 | 0 |

Replays are not much faster: most of a run is the browser and its human-paced input, not the model.

Skills are JSON files in `~/.clearcote-jet/skills` (`CLEARCOTE_JET_SKILLS`). On the command line, `--no-skill` works a
task out step by step and saves nothing; over MCP, `browse(..., reuse=False)` does the same, and `list_skills` /
`forget_skill` manage them. A skill is for one goal from one page: another search term is another skill, unless the
goal is a template (below).

A goal with `{{slots}}` in it, run with values for them, is learned as a **template**: "Log in as {{email}} with
password {{password}}" is one skill whatever the email and password, so it is learned once and replayed for every
account. The skill keeps a typed value as its slot (`{{email}}`), and a replay types its own values. A replay whose
skill has a slot you gave no value for stops at once with `needs_input`, naming the slot. A goal without `{{...}}` is
keyed exactly as before.

A slot can be **secret**: the model is shown the goal with that slot left as `{{password}}`, chooses to type the
token like any other word of the goal, and the keys pressed are the value's. The trace, the result, the saved skill
and every request to the model hold the token, never the value, even where the page shows it back.

### Steps edited by hand

A skill can be edited, or written from scratch, and then replays exactly as written. Besides the recorded steps (a
control found by its role and label), an edited skill can go to an address, wait, wait until something is true, press a
key, run the page's own JavaScript, click or type into the first element matching a CSS selector, and wrap other steps
in `if` (with `else`) and `while` (at most `max` rounds) blocks:

```json
{"steps": [
  {"kind": "if", "condition": {"type": "text", "value": "We use cookies"},
   "then": [{"kind": "click", "role": "button", "label": "Accept cookies"}], "else": []},
  {"kind": "while", "condition": {"type": "control", "value": "Load more"},
   "then": [{"kind": "click", "label": "Load more"}], "max": 10},
  {"kind": "wait_for", "condition": {"type": "url", "value": "/results"}, "seconds": 15},
  {"kind": "fill", "selector": "#q", "text": "{{query}}"},
  {"kind": "key", "key": "Enter"},
  {"kind": "js", "code": "document.querySelector('#more')?.click();"},
  {"kind": "goto", "url": "https://example.com/next"},
  {"kind": "wait", "seconds": 2}
]}
```

A condition is `{"type", "value", "not"?}`: `text` (the page shows it), `control` (a control with that label is
there), `url` (the address contains it), `selector` (an element matches it) or `js` (the expression is true in the
page). An edited skill ends wherever its steps end, and a run that cannot get through them stops there with
`diverged` and the step number (`skill.used` is `edited`): it is never learned over.

```
clearcote-jet skill get    --goal "Search for {{query}}" --url https://shop.example/    # {"ok", "skill"}
clearcote-jet skill put    --goal "Search for {{query}}" --url https://shop.example/ < steps.json
clearcote-jet skill forget --goal "Search for {{query}}" --url https://shop.example/
```

`put` checks every step first and says which one cannot run. The Clearcote Profile Manager's Tasks page edits a saved
task's steps this way.

## Results without a model

When a run finishes on a page with a list of results (search hits, products, listings), `items` holds its rows, read
from the page's layout with no model: a title, a link, a price (the sale price, not a struck-out one) and an image,
each found with a selector that works for most rows. The navigation, header and footer are left out.

## Use it

### Python

```python
import asyncio
from clearcote_jet import Session, run

async def main():
    session = await Session.launch(headless=False)
    page = await session.new_tab("https://www.gov.uk/")
    result = await run(session, "Find the date of the next bank holiday in England and Wales.", page=page)
    print(result["status"], result["url"], result["usage"]["estimated_usd"])
    for step in result["trace"]:
        print(step["step"], step["kind"], step["action"], step["probability"], step["alternatives"])
    print(result["markdown"])
    await session.close()

asyncio.run(main())
```

### Command line

```bash
clearcote-jet run --url https://docs.python.org/3/ --goal "Find the entry for asyncio.gather" --show-cursor

# keep one browser open and send it tasks
clearcote-jet browser --port 9222
clearcote-jet run --cdp http://127.0.0.1:9222 --url https://news.ycombinator.com/ --goal "Open the top story's comments"
```

Flags: `--show-cursor` (draw the mouse), `--keep-open`, `--headless`, `--no-humanize`, `--profile DIR`,
`--confirm` (stop before a click that can't be taken back), `--no-skill` (don't learn or replay; see below),
`--values JSON` and `--secret SLOT` (a template goal and its values; see above):

```bash
clearcote-jet run --cdp http://127.0.0.1:9222 --url https://shop.example/login \
  --goal "Log in as {{email}} with password {{password}}" \
  --values '{"email": "anna@one.example", "password": "..."}' --secret password
```

### Running a task across many profiles (worker)

`clearcote-jet worker` (or `python -m clearcote_jet.worker`) runs one task for another program, such as the Profile
Manager running the same task in many browser profiles: one worker process per profile and task. The program starts
it, writes one request line to its stdin, and reads events from its stdout, one JSON object per line. Stdout carries
nothing else (logs go to stderr), and it is plain ASCII.

```json
{"cmd": "run", "cdp": "http://127.0.0.1:9222", "url": "https://shop.example/login",
 "goal": "Log in as {{email}} with password {{password}}, then place the order",
 "values": {"email": "anna@one.example", "password": "..."}, "secret": ["password"],
 "confirm": true, "humanize": true, "reuse": true, "skills_dir": null, "max_steps": null}
```

| Field | Meaning |
|---|---|
| `cdp` | required: the running browser to attach to |
| `goal` | required: the task, a template when `values` is given |
| `url` | the start page, opened in a new tab of the worker's own (the tabs already open stay as they are); without it the first open tab is used, and nothing is learned |
| `values`, `secret` | the slots' values, and which of them are secret |
| `confirm` | ask before a click that can't be taken back, and before Enter outside a search box (default off) |
| `humanize` | human-paced mouse and keys (default on) |
| `reuse` | learn the task once and replay it with no model after (default on) |
| `skills_dir` | where skills are kept (default `CLEARCOTE_JET_SKILLS`, then `~/.clearcote-jet/skills`) |
| `totp` | `{"otp": "<2FA secret>"}`: a slot whose value is a 2FA code (TOTP; base32 or an `otpauth://` link), worked out when it is typed, not when the run starts (in a code's last 3 s, the next one). Always secret, and masked wherever it would show |
| `max_steps` | at most this many actions (default 60) |

Events, by `type`:

| `type` | When |
|---|---|
| `ready` | at once, with `version` |
| `step` | after each action: the step as `trace` has it (`step`, `kind`, `action`, `text`, `probability`, `url`, `replayed`...) |
| `needs_confirmation` | with `confirm`, before a click that can't be taken back: `pending` (`kind`, `label`, `role`; `item`, the text of the row or card the control is in, or for Enter the field and what was typed; `nth` among controls labelled alike) and `detail`. Nothing is clicked until the program writes `{"cmd": "approve"}`; `{"cmd": "cancel"}`, or closing stdin, cancels. After an approval the task goes on from there (a replay from its next step), and the next such click is asked about again |
| `result` | the end: `status`, `detail`, `url`, `title`, `elapsed_ms`, `actions`, `decisions`, `usage`, `skill`, `pending`, `markdown` (at most 4,000 characters, `markdown_truncated`), `items` (at most 200 rows) and `items_count`. Exit code 0 |
| `error` | the request was wrong, the browser could not be reached, or the task failed: `message`. Exit code 1 |

`status` in the result is one of those under [Reading a result](#reading-a-result), plus `cancelled` (a click was
not approved) and `stopped` (the program wrote `{"cmd": "stop"}`, which ends the task as soon as it can, at any time).
A secret value never appears in an event: it is written as its `{{slot}}`. The worker only disconnects at the end:
the browser and its other tabs keep running, and its own tab stays open for a look.

### Reading values you can only describe

Say what you want in words and get back a selector for it, so everything after the first read needs
no model at all:

```bash
clearcote-jet read --url https://example.com/product   --want '{"fields":[{"name":"price","type":"money","ask":"the monthly price in euros"},
                     {"name":"available","type":"boolean","ask":"whether it can be ordered now"}]}'
```

```json
{
  "selectors": {"price": "#buybox .a-price", "available": "#availability"},
  "confidence": {"price": 0.96, "available": 0.91},
  "values": {"price": "1.249,00 €", "available": "In stock"},
  "missing": []
}
```

The model never writes a selector. The page offers the values it can be read from, each with a
selector already proved to find it again; the field's own type throws out the ones it rules out — a
money field is not asking for "4 reviews" — and the model only chooses among what is left. So the
answer is always a selector that works on the page it was found on, and `missing` names anything it
would not guess at. A wrong selector is worse than none when it is going to be read from now on.

`--cdp` reads the page a browser already has open rather than fetching it again; `--row SELECTOR`
reads inside one repeating row and gives selectors relative to it, so they work on every row.
One read of two fields costs about 1,900 input tokens — $0.00008 at the published rate.

### As a tool for your AI assistant (MCP)

```json
{
  "mcpServers": {
    "clearcote-jet": {
      "command": "clearcote-jet-mcp",
      "env": { "TYPESAFE_API_KEY": "...", "CLEARCOTE_LICENSE_KEY": "..." }
    }
  }
}
```

Your assistant gets these tools:

| Tool | What it does |
|---|---|
| `browse(goal, url?, tab_id?, confirm?, reuse?, values?, secrets?)` | runs a whole task and returns every step, the rows of any list of results, and the page content. A task started from a `url` is learned once and replayed with no model after (`reuse=False` turns that off); `confirm=True` stops before any click that can't be taken back and says which `act` call goes ahead; `values` fills `{{slots}}` in the goal, `secrets` types a login the assistant never sees (below) |
| `snapshot(tab_id?, url?, screenshot?, format?)` | shows a tab exactly as Jet sees it: the numbered element table (`[3] button "Send request"`), the tab's file fields (`[f1]`) and the visible text, optionally with an image. `format="json"`: the same view as one JSON object, for a program |
| `act(tab_id, op?, target?, instruction?, text?, modifiers?, screenshot?)` | one step by hand: `op` + `target` from the latest snapshot (`CLICK "3"`, `TYPE_TEXT "1"` with `text`, `SELECT "4:2"`, `SCROLL_DOWN`, `FIND_TEXT` with `text`, `GO_BACK`, `GO_FORWARD`), with no model call; or `instruction` in plain words, one decision. `modifiers=["ControlOrMeta"]` (or `Shift`, `Alt`...) holds keys during a click |
| `upload(tab_id, files, field?)` | puts files from the upload folder in a file field: in a frame, behind a site's own "Upload" button, or in the file picker a click opened. A second upload replaces the first; `[]` empties the field |
| `list_tabs()` | the open tabs, also the ones a site opened |
| `list_skills()`, `forget_skill(goal, url)` | the tasks it has learned; forget one so it is worked out again |
| `close_tab(tab_id)` | closes a tab |

**Logging in.** The assistant never needs the password. Set it, and the website it belongs to, in the server's `env`:

```json
"env": { "CLEARCOTE_JET_SECRET_SHOP": "...", "CLEARCOTE_JET_SECRET_SHOP_ORIGIN": "https://shop.example" }
```

The assistant then calls `browse("Log in as ann@shop.example with password {{SHOP}}", url=..., secrets=["SHOP"])`. Jet types it
only while the page, and the frame the field is in, are on exactly that website (`https`, or `http` on this machine;
several with a comma between them); anywhere else the run stops with `reason: wrong_site`. Its value is taken out of every
reply, every model request and every saved skill. It cannot be taken out of a screenshot, and a page that shows it in
another form (reversed, one letter at a time) is not recognised.

**For coding assistants** there is a ready-made skill in [`skills/clearcote-jet`](skills/clearcote-jet/SKILL.md): copy that folder
to `~/.claude/skills/`, or to where your assistant keeps its skills.

When `browse` stops (`blocked`, `needs_input`), the assistant can look with `snapshot`, do a step with `act`, and hand
back to `browse(goal, tab_id=...)`. A tab the site opens during a call (a link with `target=_blank`, a popup, a
ctrl+click) gets a `tab_id` of its own, and the reply names it (`new tab opened by the page: t4`); tabs you open by hand
while nothing runs stay yours. A file picker a click opens is caught instead of shown, and the reply says `upload`
answers it. `act` returns the new snapshot, so steps chain; if what a step depends on changed
since the snapshot, it does nothing and answers `stale`. Tabs stay open between calls, several tasks can run at once in
their own tabs (a second call on a busy tab answers `busy`), and the browser shuts itself down after a few idle minutes.
It also closes, with its temporary files, when the server stops (its input closed, Ctrl+C, Ctrl+Break, SIGTERM or
SIGHUP); not after a forced kill of the server, and on Windows a Ctrl+Break also ends Playwright's driver at once,
which leaves its `playwright-artifacts-*` folder in the temp directory. Screenshots are taken without touching the page's DOM; one over 200 KB is saved to a file and its path returned
instead of the image.

Guard rails: every tool carries MCP annotations (`snapshot` and `list_skills` only read; `browse` and `act` can change
things on websites), so a client can decide which calls need your approval. Only `http`/`https` urls are accepted,
read the way the browser reads them (`file:`, `view-source:`, `chrome:` and every other scheme are refused, always),
and this machine, the local network and cloud metadata addresses are refused: for the url a tool gets and for every
request the browser then makes (redirects, images, frames, script requests, popups; the browser's own `chrome:` and
`chrome-extension:` resources, such as its PDF viewer's, pass), unless `CLEARCOTE_JET_ALLOW_PRIVATE_EGRESS=1` (needed
for local servers). `upload` takes files only from one folder, `CLEARCOTE_JET_UPLOAD_DIR` (default
`~/.clearcote-jet/uploads`): a path outside it, also through `..` or a link, is refused, so whatever a page tells an
assistant, no other file on the machine can be sent to a site. Checking every request turns the browser's HTTP
cache off. Not covered: WebSocket connections a page script opens, a host name whose address changes between the
check and the browser's own lookup (DNS rebinding), a redirect in the very first load of a popup, and redirects of
requests made inside workers or cross-site frames. Every call has a time limit (typing gets extra time per character;
the tab stays open when it runs out), and page content comes back between `<untrusted_page_content>` tags that nothing
on the page can close or imitate: the text and title in one block, every element label (also where a status detail
or a progress message quotes one) in tags of its own, and an error the browser raised, which can quote the page, in a
block below the error's own lines.

### Settings

Put them in `.env` (see `.env.example`) or the environment:

| Variable | Default | What it does |
|---|---|---|
| `TYPESAFE_API_KEY` | required, or the next | key for the decision model (from console.typesafe.ai) |
| `OPENROUTER_API_KEY` | unset | reaches the same decision model through OpenRouter; used when there is no `TYPESAFE_API_KEY` |
| `CLEARCOTE_JET_SECRET_<NAME>`, `CLEARCOTE_JET_SECRET_<NAME>_ORIGIN` | unset | MCP server: a secret `browse` may type as `{{NAME}}`, and the website it is typed on |
| `CLEARCOTE_LICENSE_KEY` | `~/.clearcote/license.key` | your Clearcote licence; without one the open build runs |
| `TEXT_MODEL_BASE_URL`, `TEXT_MODEL_API_KEY`, `TEXT_MODEL` | unset | optional OpenAI-compatible model that writes typed values; without it Jet types words taken from your goal |
| `CLEARCOTE_JET_PROFILE` | `~/.clearcote-jet/profile` | browser profile; cookies and consent choices persist |
| `CLEARCOTE_JET_PROXY` | unset | route through a proxy; timezone, language and location follow its exit IP |
| `CLEARCOTE_JET_HEADLESS` | off | `1` runs without a window |
| `CLEARCOTE_JET_HUMANIZE` | on | `0` switches to instant clicks and typing |
| `CLEARCOTE_JET_CDP` | unset | attach to a browser that is already running |
| `CLEARCOTE_JET_IDLE_MINUTES` | `5` | MCP server: close the browser after this long without calls |
| `CLEARCOTE_JET_TASK_TIMEOUT` | `900` | MCP server: seconds a `browse` call may run before it is stopped |
| `CLEARCOTE_JET_TOOL_TIMEOUT` | `120` | MCP server: the same for every other call (`act` gets 0.5 s more for each character it types) |
| `CLEARCOTE_JET_ALLOW_PRIVATE_EGRESS` | off | MCP server: `1` allows urls on this machine or the local network (still `http`/`https` only) |
| `CLEARCOTE_JET_INLINE_IMAGE_MAX` | `200000` | MCP server: the largest screenshot (bytes) sent as an image; a bigger one is saved to a file |
| `CLEARCOTE_JET_SCREENSHOTS` | `~/.clearcote-jet/screenshots` | MCP server: where those are saved; the newest 20 are kept |
| `CLEARCOTE_JET_UPLOAD_DIR` | `~/.clearcote-jet/uploads` | MCP server: the only folder `upload` takes files from |
| `CLEARCOTE_JET_SKILLS` | `~/.clearcote-jet/skills` | where learned tasks are kept, one JSON file each |
| `CLEARCOTE_JET_USD_PER_MTOK` | `0.042` | rate used for the cost estimate |

## Reading a result

| Field | Meaning |
|---|---|
| `status` | `done`, `blocked` (nothing on the page, its closed menus and scroll boxes included, can move it forward, or it scrolled 12 times in a row), `needs_input` (the goal lacks a value a field needs, or a template slot has no value), `needs_confirmation` (with `confirm`: the next click can't be taken back), `cancelled` (with `confirm` and an `approve` callback: the click was not approved), `budget` (hit the step cap) or `error` |
| `reason` | why it stopped, with `blocked` and `budget`: `needs_login`, `bot_check`, `page_error`, `wrong_site` (a secret kept for another website) or `no_way_on`. With `done`: `unsure` when a second look at the page doubted it, so check |
| `quote` | the line of the final page that answers the goal: `text` (copied from the page, never written by a model), `url` and `probability`. `null` when the goal asks for no information or no line was a clear answer |
| `trace` | every step: what was done, the text typed, its probability, the runner-up options and how long the decision took (replayed steps are marked `replayed`) |
| `stale` | steps that were decided again because the page changed before Jet could act |
| `usage` | decision-model tokens and requests, `estimated_usd`, and any text-model tokens |
| `markdown` | the parts of the final page that answer the goal; for a run that did not finish, what was on screen |
| `items` | the rows of the final page's list of results (title, link, price, image), read without a model; empty if there is none |
| `skill` | with skills: `learned`, `replayed`, `shortcut` (the rows came straight from the request behind the list) or `repaired` |
| `pending` | with `confirm`: the click (or Enter) it stopped before, and in `item` the row it belongs to |

## How it works

1. **Look.** Jet lists the controls a person could use right now: visible, enabled, not hidden behind a pop-up,
   including those inside embedded frames (iframes), same-site or cross-site. A radio button or checkbox the site draws
   itself over a hidden one is listed too, and clicked on its label. Date and time fields take a date as the goal writes
   it ("14 February 2027", "7:30 pm"). Password fields can be filled
   but are never read: Jet only sees whether one is empty, never what it holds. When it gets stuck on a page (the
   model finds no way forward there, or it has scrolled three times in a row), it also lists the links inside the
   page's closed menus: navigation dropdowns, menu panels and collapsed sections, each named by its menu
   (`Docs › Recommended settings`). To click one, it opens the menu the way a person does, pointing at it (or
   clicking it, if pointing opens nothing), moves down inside the menu and clicks the link. It lists, too, what is
   scrolled out of view inside a box that scrolls on its own (a phone menu's panel, a dialog, a side list, a row of
   cards), which scrolling the page does not reach; it wheels over that box until the control is in view. While a
   field is being typed into, it lists the rows of the suggestion list open under it, each named by its field
   (`From Station › Chongqing 重庆`), even where those rows are plain elements with no role of their own — on a
   picker that keeps the real value in a hidden field (station and airport codes, address ids), clicking a row is
   the only thing that selects anything, and the field says so (`suggestions=3`) until one is picked.
2. **Decide.** One request to the decision model picks the kind of step and the control together, with a probability for
   every option. The model only chooses from that list; it never writes code or coordinates.
3. **Act.** Jet checks that the page has not changed, then moves the mouse along a curved path, clicks, and types key by
   key. Page reads run in a separate, isolated context, so the page's own scripts don't see them. On a long page it can
   also jump to words from your goal, through the page's own anchor when there is one.
4. **Answer.** When the goal is met, the page is turned into markdown, and the sections around where the run ended are
   scored against the goal. A list of results on the page is read row by row, from its layout, with no model.
   Before it says `done` after typing or choosing something, it asks once whether the page has taken that in, so a value
   typed without pressing Calculate or Save is not taken for the answer.
5. **Remember.** A finished task is saved as a skill (see below), so the next run of it needs no model.

## Examples

| File | What it shows |
|---|---|
| [`examples/quickstart.py`](examples/quickstart.py) | the smallest program: one goal, the steps, the answer |
| [`examples/run_task.py`](examples/run_task.py) | any goal in a visible window with the cursor drawn; the run is saved to `runs/` |
| [`examples/gallery.py`](examples/gallery.py) | four tasks on four kinds of site, with a summary |
| [`examples/estimate_cost.py`](examples/estimate_cost.py) | tokens and dollars for your saved runs, projected per 1,000 tasks |
| [`examples/record_demo.py`](examples/record_demo.py) | records live runs and turns them into a captioned MP4 and GIF (needs ffmpeg) |

## Known limits

- On a long page it jumps to a section the goal names; when the goal names none, it may scroll rather than use a table
  of contents, and stops after 12 scrolls in a row with `blocked`.
- `browse` does not follow a link into a new tab or upload files by itself: over MCP, the new tab gets an id and
  `upload` fills file fields. Closed shadow roots, canvas apps and CAPTCHAs are not handled. Controls inside iframes
  are, also those further down in the iframe. Cards can be dragged to another column (elements marked as draggable),
  and items double- or right-clicked where the page says that is how it works. Dragging inside an iframe, free drawing
  and sorting within one list are not handled.
- Links inside closed menus, and controls scrolled away inside a scroll box, are offered only once a run is stuck on
  a page, and one level deep: a submenu inside a menu is not opened, nor a box scrolled away inside another box.
- `done` is the model's judgement. Check what matters.
- `confirm` knows a click that can't be taken back by the words on it, in 18 languages, and asks the decision model about a
  button whose name does not say what it does ("Proceed"). The model goes by what the page says: a page that does not tell what
  the button does can still get past it.
- Week and colour fields are not filled. A date with only numbers that reads two ways (03/04/2027) is read in the order
  of the browser's language: month first in US English, day first elsewhere.
- Comparing items across a list ("the cheapest") is unreliable when the list does not fit on one screen.
- Jet only types words that appear in your goal (unless you configure a text model), so write the values into it.

Built for privacy, testing, research and lawful automation.

## Development

```bash
pip install -e . pytest ruff
python -m playwright install chromium      # optional: the tests that need a browser use it, else they skip
ruff check . && pytest tests -q            # offline: no network, no model calls
python tests/e2e/check_browser_layer.py    # visible browser, scripted steps, a local test page
python tests/e2e/check_full_loop.py        # the whole loop with a stand-in for the model
python tests/e2e/check_frames.py           # controls inside same-site and cross-site iframes
python tests/e2e/check_mcp_tools.py        # snapshot and act on a local form (one live step if a key is set)
python tests/e2e/check_mcp_stdio.py        # the MCP server over stdio, as an assistant runs it
python tests/e2e/check_mcp_hardening.py    # annotations, refused local urls, time limits, big screenshots to a file
python tests/e2e/check_skills.py           # learn, replay, repair, lists, the request shortcut, confirm and find
python tests/e2e/check_secret_login.py     # a login with a secret kept for one website, and a "Proceed" that buys (live: needs a key)
python tests/e2e/check_worker.py           # the worker as a process: a template learned, replayed with other values, approve and cancel
```

## More from Clearcote

<img src="docs/assets/clyde.svg" alt="Clyde, the Clearcote chameleon" width="120" align="right" />

| | |
|---|---|
| [Clearcote Browser](https://github.com/clearcotelabs/clearcote-browser) | The browser itself, with SDKs for Python, Node.js and .NET |
| [Profile Manager](https://github.com/clearcotelabs/clearcote-profile-manager) | Create, organize and launch browser profiles from a desktop app |
| [Profiles](https://github.com/clearcotelabs/clearcote-profiles) | Ready-to-use device profiles from real machines |
| [Tracker](https://github.com/clearcotelabs/clearcote-tracker) | Which websites work in the Clearcote browser |
| [Hermes plugin](https://github.com/clearcotelabs/hermes-browser-clearcote) | Clearcote as the browser for Hermes Agent |

[Website](https://www.clearcotelabs.com/?utm_source=github&utm_medium=readme&utm_content=more) · [Docs](https://www.clearcotelabs.com/docs?utm_source=github&utm_medium=readme&utm_content=more) · [Pricing](https://www.clearcotelabs.com/pricing?utm_source=github&utm_medium=readme&utm_content=more) · [Discord](https://discord.gg/WxvCjAnXZm)

## License

MIT, see [LICENSE](LICENSE).
