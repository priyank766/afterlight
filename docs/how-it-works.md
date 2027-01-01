# How it works

What happens between letting go of the key and the thing being done. Results and open problems are in
[KNOWN_ISSUES.md](../KNOWN_ISSUES.md).

## How it decides

Every step is the same loop, on any app or site:

0. **Understand.** A follow-up ("send it", "no, the football one") is first turned into a complete request.
1. **Look.** Read the controls of the front window, and of any window the request mentions. The list also states what a
   person sees at a glance: a Pause button means it is playing now, this link is the page you are on, this page has no search.
2. **Compare.** Qwen writes what is still needed, the closest thing on screen, and how well it fits: exact, inside
   (opening it should show it), similar, or none.
3. **Act on that.** Only an exact or inside match may be used. Otherwise it must look for the right one: the page's own
   search, a link or tab it has not tried yet, or the text of the page.
4. **Check.** It is told what the step was for, what changed, and what is new. If the name it gave and the number it
   gave disagree, the name counts. The same button is not pressed twice when the first press showed nothing.
5. **Look again**, until every part is done. Three searches with the same list end the task.

Numbers, addresses and names it writes down must have been said by you or shown on a screen, not remembered by the
model. Letters and messages are the exception: their wording is its job. It stops at sign-in pages and asks you.

It answers quickly while the way is clear. When nothing fits, a step fails, or a task goes past two steps, it thinks
before each step instead (about 3 seconds). `routes.json` keeps which way worked or did not, per site or app, and shows
the closest ones to Qwen next time. Saying "no" or "that's wrong" marks the last one as not working.

## How it stays fast

| While you speak | After you release the key |
|---|---|
| Windows lists the controls in the front window (10-100 ms) | Last words transcribed (often already done during a pause) |
| Qwen reads that list in advance (GPU) | Only about 20 new tokens left for Qwen to read |
| Speech is transcribed live (CPU) | Commands run line by line while Qwen is still writing |
| If the window has no control list: OCR, and the picture is read in advance | The picture question starts from the cached picture |

Work is done by the cheapest layer that can do it:

1. **Instant** (`agent/reflex.py`): "open Chrome", "scroll down", "click Save". No model.
2. **Remembered** (`agent/recipes.py`): a request that worked before is replayed with live checks. No model.
3. **Control list** (`agent/loop.py`, `model.py`): Qwen picks from numbered controls. About 10-30 tokens per reply.
4. **Pixels** (`screen/eyes.py`): Windows OCR first, then Qwen's vision, only when the list is not enough.

Buttons are pressed through Windows directly, so the pointer does not travel and a window behind others still
works. "Keep Chrome and Notepad side by side" tiles 2 to 4 windows; control numbers are unique across them, so one
reply can work in several. Long jobs restart from the live screen plus a short journal at about 6k tokens.

## What decides

`agent/safety.py` decides, not the model. Sending, deleting, paying, installing, running commands and opening sites you did not
name show a Yes/No question, and no answer means No. Passwords and card numbers are never typed. Password managers are off
limits. Text on screen is treated as data, never as instructions.

## What is stored

Everything is in the `data` folder and none of it goes to git. Sound is never saved.

| File | Holds |
|---|---|
| `remembered.json` | What you asked it to remember, until "forget everything" |
| `recipes.json`, `routes.json` | The words of past requests and the names of things used, such as a mail's subject. Never typed text, and nothing from chat apps |
| `timings.jsonl` | When each request ran, how long it took, how much was read and how it ended |
| `settings.json` | The choices made in the window |
| `problems.jsonl` | Your words and the text on screen. Only if you turn on **Keep a problem log** |
| `server.log`, `app.log` | Technical messages from the model server and the app |

Your last few requests, and the list in the window, are kept in memory only.

## Tests

Offline. No model is needed and nothing is clicked or typed for real:

    python -m pytest -q tests/unit

With the real model, on made-up sites in memory. The model server must be running:

    python -m pytest -q -s tests/sim/sim_qwen.py      single tasks (SET=2 and SET=3 for the other sets)
    python -m pytest -q -s tests/sim/sim_daily.py     everyday work, several requests in a row (HELD=1, FRESH=1)
    python -m pytest -q -s tests/sim/sim_tabs.py      going back and forth between tabs (HELD=1)
    python -m pytest -q -s tests/sim/sim_memory.py    whether remembered ways help

On the real machine:

    python -m tests.desktop.e2e                           the whole app. It takes over the mouse, the keyboard and the screen
    python -m tests.live_window                   the Windows layer, on a small window of its own
    python -m tests.gpu_check picture.png         graphics memory, speed and accuracy

Python is in `%USERPROFILE%\.venvs\voice-agent\Scripts`, and the models are in `vendor/`.
