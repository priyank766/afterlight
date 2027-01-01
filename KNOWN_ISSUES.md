# Known issues

## Test results

The real Qwen model, working from typed requests on made-up sites and apps held in memory. Real websites are messier.

| Set | First time | After fixes |
|---|---|---|
| Single tasks, set 1 | 10 of 19 | 19 of 19 |
| Single tasks, set 2 | 8 of 16 | 16 of 16 |
| Single tasks, set 3 | 10 of 13 | 13 of 13 |
| Everyday sessions | 14 of 18 sessions | 28 of 28 requests |
| Everyday sessions, kept aside | 9 of 14 requests | 14 of 15 |
| Everyday sessions, written last | 12 of 16 | 15 of 16 |
| Two or three tabs, kept aside | 12 of 15 | 15 of 15 |

**"First time" is the better guide to new requests.** The last column is on tasks whose failures were studied and fixed, and
the single-task sets were not repeated on the newest version. Results move by one or two between runs.

With speech instead of typing, the last two everyday sets first scored 8 of 13 and 11 of 15.

## What goes wrong

- **Close is not the same.** Asked for something that is not there, it may offer the nearest thing. A film that was not
  listed led to a question about booking another one. Read the question before you press Yes.
- **Slow to give up.** It can take up to 16 steps to say that something is nowhere to be found.
- **Needless questions.** "Which one do you mean?" sometimes appears when the answer was on screen.
- **Unsure after success.** When a page shows no sign that anything happened, it says it could not confirm it.
- **Wrong shortcuts.** It may remember a way that did not really work. Say "that's wrong" and it stops using it.
- **Names.** Names are misheard more often than other words. Add the ones you use under **Settings → Names and words**.
- **Administrator windows.** Caps Lock is probably not noticed while a program running as administrator is in front.

## Not tested yet

- **Accents.** Speech was measured with two synthetic American voices only: 1 to 3% of words wrong in quiet, about 10% in
  mild noise, and 39 to 41% with someone else talking. Other accents, Indian English included, may do worse.
- Signed-in sites such as Gmail and WhatsApp Web
- Taking over with the mouse in the middle of a long task
- Sessions of an hour or more
- `setup.ps1` from start to finish on a second laptop
