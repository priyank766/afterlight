# Design

What each part has to do. [how-it-works.md](how-it-works.md) describes the
machinery; this page decides what it is for.

**The product in one line:** hold a key, say what you want, and it happens in the app or tab you meant, while you keep
control.

## 1. Memory

A request is rarely complete by itself. There are three memories, from short to long:

| Memory | Holds | Lasts | Used for |
|---|---|---|---|
| Screen | The window in front, plus windows the request names | This step | Acting |
| Session | The last 4 requests: which tab or window each ended in, what came of it, and what that page said | 30 minutes, in RAM only | "go back and add it", "the amount of that bill" |
| Learned | Which way worked, per site or app | On disk | Getting there faster next time |

- A request belongs to a **place**. "Back to the video" is a place, not a search.
- An unfinished request is remembered as unfinished, with what was already done, so "continue" and "no, make it 8" work.
- A fact read in another tab counts as seen. It may be written down without going back to look.
- "Remember that my landlord is Mr Kulkarni" is kept on disk, in `remembered.json`, until "forget everything". Secrets are refused.
- Prices are compared by code, not by the model, so "the cheaper one" is the cheaper one.
- "Forget that" clears the session memory only. Pages with a password field and chat apps are never kept.

## 2. Speed

Each request takes the cheapest route that can do it: instant (no model), remembered, one quick look, then thinking.

| Kind | Target |
|---|---|
| Open, scroll, switch tab, search a known site | under 1 s |
| One step on the page in front | under 3 s |
| Question answered by the page in front or by memory | under 3 s |
| Several steps | first action within 3 s, then 2 to 3 s a step |

The part of a request that needs no model runs at once, and only the rest goes to the model: "go to the second tab" is
instant even when "and pause it" is not.

## 3. Control

- **Stop:** say stop, press Esc twice, or touch the mouse or keyboard. Nothing more happens after that.
- **Continue:** "continue" picks up an unfinished request from the live screen, not from the start.
- **Speak while it works:** it pauses to listen. "Also ..." is added to the end, silence lets it go on, and anything else
  replaces the request.
- **Approve:** sending, paying, deleting and installing always ask. No answer means no. After a No, it says what is left
  as it was.

## 4. Long tasks

- A request with several parts is a checklist. The bar shows which part it is on, and it is not done before every part is.
- What limits a task is lack of progress, not length: it goes on while the screen keeps moving forward, and stops when
  nothing new happens. A search that finds nothing sends it to the other tabs, not to a second search.
- Long tasks restart their context from the live screen, the checklist and a journal, so step 40 costs the same as step 4.

## 5. Replies

- One sentence, the answer first: "Rs 1,910, due 9 January."
- When it fails: what is done, what is not, and why. No talk about itself.
- No more than was asked: opening a mail is not answering it.
- It says done only for what the screen showed. The reply stays up long enough to be read.

## 6. Voice

- The laptop microphone, not a headset's phone-quality one. Words are expected from the screen, the open tabs, the
  session memory, a few common names, and the ones you add in Settings.
- What was heard is shown at once, so a mishearing is seen before it does harm.
- A misheard name is matched by sound to something on the screen or in memory; if two fit, it asks.

## Taken from other projects

Ideas, not code.

- [openSkydive](https://github.com/ThinkFlowLab/openSkydive) and [Freefall](https://walidboulanouar.github.io/freefall/):
  speech pauses the task instead of ending it, and follow-ups join the running list.
- Freefall: preferences are stated ("remember that"), not guessed, and simple commands need no model.
- [NOCA](https://github.com/NVIDIA/NOCA): the model does not decide alone that a long task is finished. Each part is
  checked.

## Checks

One scenario per rule, in `tests/unit/test_design.py` (offline) and `tests/sim/sim_tabs.py` (real model, invented sites).
