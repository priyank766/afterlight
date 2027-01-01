"""The command language between the model and the computer: one short command per line.

A line runs as soon as its newline arrives, so the first action starts while the model is still
writing the second. The GBNF grammar makes an invalid command impossible to generate, and allows
commands that change the plan (open, look, ask, done...) only as the last line.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

FOCUSED = 0  # "type 0 TEXT": whichever field gains focus after the previous click


@dataclass
class Cmd:
    op: str
    id: int | None = None
    text: str = ""
    n: int = 0
    options: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        bits = [self.op] + ([str(self.id)] if self.id is not None else [])
        if self.op == "scroll":
            bits += [self.text, str(self.n)]
        else:
            bits += ([self.text] if self.text else []) + ([str(self.n)] if self.n else [])
        return " ".join(bits) + "".join(f" | {o}" for o in self.options)


HELP = """\
click 12                     click control 12
double 12                    double-click it
close 12                     close tab 12
right 12                     right-click it
type                         then a field's ID and the text: replaces what is in it. ID 0 is the field your last click opens
keys ctrl+s                  press keys
scroll down 5                scroll (or: scroll up 5)
wait 500                     wait for the screen, in ms
note                         then a fact to remember for later
need                         first line of every reply, in three parts: what the request still needs; the closest thing on
                             this screen, by its own words; and exact, inside, similar, none or unclear
point                        then an ID and a short note: only shows the user where it is, opens nothing. Only for "where is"
Each of these ends your reply:
next                         show me the new screen
open                         then the name of an app, window or website that is not listed: start it or switch to it
tile                         then 2 to 4 app names with | between them: side by side, only if the user asks for that
find                         then its name: look for something that is not here, with this page's own search
look                         then a description of an icon, drawing or picture that has no ID; you get an ID back
read                         look for the answer in all the text of this page, including parts not in view
shot                         save a screenshot of this window
see                          look for the answer in the picture of the window: photos, charts, video
ask                          then a question and 2 or 3 choices with | between them, only when you cannot decide
done                         then the answer, or what you did, in one short sentence"""

GRAMMAR = r'''
root   ::= need (("exact" | "inside") "\n" act{0,7} end | ("similar" | "none") "\n" lead | "unclear\n" ask "\n")
lead   ::= find "\n" | ("read" | open | look | "done I could not find " text) "\n" | (click | scroll | keys | type "\nkeys enter") "\nnext\n"
act    ::= (close | click | type | keys | scroll | wait | point | note) "\n"
need   ::= "need " part " | here " part " | "
find   ::= "find " text
part   ::= [^\n|]{2,90}
end    ::= ("next" | "shot" | find | read | open | tile | look | see | ask | done) "\n"
close  ::= "close " id
click  ::= ("click " | "double " | "right ") id
type   ::= "type " ("0" | id) " " text
keys   ::= "keys " (named | (mod "+"){1,2} (named | [a-z0-9] | [-=,./;]))
mod    ::= "ctrl" | "shift" | "alt" | "win"
named  ::= "enter" | "tab" | "esc" | "space" | "backspace" | "delete" | "home" | "end" | "pageup" | "pagedown" | "up" | "down" | "left" | "right" | "f" [1-9] | "f1" [0-2]
scroll ::= "scroll " ("down " | "up ") [1-9] [0-9]?
wait   ::= "wait " [1-9] [0-9]{1,3}
point  ::= "point " id " " text
open   ::= "open " text
note   ::= "note " text
tile   ::= "tile " opt " | " opt (" | " opt){0,2}
look   ::= "look " text
see    ::= "see"
read   ::= "read"
ask    ::= "ask " opt " | " opt " | " opt (" | " opt)?
done   ::= "done " text
id     ::= [1-9] [0-9]{0,3}
text   ::= [^\n]+
opt    ::= [^\n|]{1,60}
'''

ENDS_TURN = {"next", "find", "read", "shot", "open", "tile", "look", "see", "ask", "done"}
CHANGES_SCREEN = {"find", "close", "click", "double", "right", "type", "keys", "scroll", "open", "tile"}


def parse(line: str) -> Cmd | None:
    """Returns None for anything malformed; the caller reports it rather than guessing."""
    line = line.strip()
    op, _, rest = line.partition(" ")
    rest = rest.strip()
    if op in ("click", "double", "right", "close"):
        return Cmd(op, id=int(rest)) if rest.isdigit() else None
    if op in ("type", "point"):
        m = re.match(r"(\d+)\s+(.+)$", rest)
        return Cmd(op, id=int(m[1]), text=m[2]) if m else None
    if op == "scroll":
        m = re.match(r"(up|down)\s*(\d{1,2})?$", rest)
        return Cmd(op, text=m[1], n=int(m[2] or 3)) if m else None
    if op == "wait":
        return Cmd(op, n=min(3000, int(rest))) if rest.isdigit() else None
    if op == "ask":
        parts = [p.strip() for p in rest.split("|") if p.strip()]
        return Cmd(op, text=parts[0], options=parts[1:5]) if parts else None
    if op == "tile":
        parts = [p.strip() for p in rest.split("|") if p.strip()]
        return Cmd(op, options=parts[:4]) if len(parts) > 1 else None
    if op == "shot":
        return Cmd("shot") if not rest else None
    if op in ("open", "keys", "look", "see", "note", "done", "plan", "need", "read", "find"):
        return Cmd(op, text=rest) if rest or op in ("done", "read", "see") else None
    return Cmd("next") if op == "next" and not rest else None


class LineStream:
    """Turns streamed tokens into complete lines."""

    def __init__(self) -> None:
        self.buf = ""

    def feed(self, chunk: str) -> list[str]:
        self.buf += chunk
        *lines, self.buf = self.buf.split("\n")
        return [x for x in lines if x.strip()]

    def flush(self) -> list[str]:
        out, self.buf = ([self.buf] if self.buf.strip() else []), ""
        return out
