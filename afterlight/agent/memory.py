"""What was asked earlier, where it happened, and what those pages said.

A request often builds on another one: "go back to the video", "reply with the amount of that bill". The screen shows only
the tab in front, so the rest has to be remembered. Everything here is in memory only: it is gone when the app closes, and
what is older than KEEP seconds is never used."""
from __future__ import annotations

import json
import re
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

from ..screen import perceive

KEEP = 30 * 60
TURNS, PAGES, LINES = 4, 24, 400
_SAYS = {"text", "item", "cell", "link", "doc", "treeitem", "ocr"}  # what a page tells; its buttons and fields say little
_SUFFIX = re.compile(r" - (Google Chrome|Microsoft\W+Edge|Brave|Mozilla Firefox|Vivaldi|Opera).*$")


_LEAST = re.compile(r"\b(cheap(?:er|est)|low(?:er|est)|least|less|small(?:er|est)|short(?:er|est))\b", re.I)
_MOST = re.compile(r"\b(costl(?:ier|iest)|(?:more|most) expensive|pric(?:ier|iest)|high(?:er|est)|bigg(?:er|est)|larg(?:er|est)|long(?:er|est))\b", re.I)
_PRICE = re.compile(r"(?:rs\.?|inr|usd|eur|gbp|[₹$€£])\s?(\d[\d,]*(?:\.\d+)?)", re.I)


def compared(said: str, talk: str) -> str:
    """The request with "the cheaper one" spelled out: a small model gets it wrong even with both prices before it.
    Only prices are compared, and only the ones said together in the latest result that has two of them."""
    least, most = _LEAST.search(said), _MOST.search(said)
    if bool(least) == bool(most):
        return said
    for line in reversed(talk.splitlines()):
        pieces = [p for p in re.split(r"(?:, and |; |, but |\. |, (?=[A-Za-z])| and | while | but )", line.split(" -> ", 1)[-1]) if len(_PRICE.findall(p)) == 1]
        cost = lambda p: float(_PRICE.search(p)[1].replace(",", ""))
        pieces.sort(key=cost, reverse=bool(most))
        if len(pieces) > 1 and cost(pieces[0]) != cost(pieces[1]):
            word = least or most
            end = word.end() + len(re.match(r"(?:\s+one)?", said[word.end():], re.I)[0])
            begin = len(re.sub(r"\bthe\s+$", "", said[:word.start()], flags=re.I))
            what = _PRICE.split(pieces[0])[0].strip(" .:-")
            what = re.sub(r"\s*\b(cost|costs|is|are|was|at|for|priced|priced at|costs about)$", "", what, flags=re.I)
            if re.search(r"\w{3}", what) and not re.fullmatch(r"(it|this|that|the other( one)?|one)", what, re.I):
                return said[:begin] + what + said[end:]
            return f"{said[:end]} ({pieces[0].strip(' .')}){said[end:]}"
    return said


def name_of(title: str) -> str:
    """A window's title without the browser's name: the same words as on its tab."""
    return _SUFFIX.sub("", title).strip()


@dataclass
class Page:
    title: str
    lines: "OrderedDict[str, None]" = field(default_factory=OrderedDict)
    at: float = 0.0


@dataclass
class Turn:
    said: str
    want: str
    result: str
    page: tuple  # key of the page it ended on
    worked: bool
    at: float
    did: str = ""  # the last things done for it


_SECRET = re.compile(r"\b(password|passcode|pin|otp|cvv|card number|aadhaa?r|secret|api key)\b|(?:\d[ -]?){12,}", re.I)


class Told:
    """What the user asked to be remembered, in their own words. The only part of the memory that is kept on disk."""

    def __init__(self, path: Path | None = None) -> None:
        self.path, self.items = path, []
        try:
            self.items = [str(x) for x in json.loads(path.read_text(encoding="utf-8"))] if path and path.exists() else []
        except (OSError, ValueError) as e:
            print("remembered:", e)

    def add(self, text: str) -> bool:
        if _SECRET.search(text):
            return False
        self.items = ([x for x in self.items if x.lower() != text.lower()] + [text[:200]])[-20:]
        self.save()
        return True

    def clear(self) -> None:
        self.items = []
        self.save()

    def save(self) -> None:
        if self.path:
            try:
                self.path.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")
            except OSError as e:
                print("remembered:", e)

    def about(self, request: str, n: int = 4) -> str:
        """The ones that bear on this request."""
        score = perceive.rank(self.items, request)
        return "; ".join(self.items[i] for i in sorted(sorted((i for i, s in enumerate(score) if s > 0), key=lambda i: -score[i])[:n]))


class Memory:
    def __init__(self, clock=time.monotonic) -> None:
        self.clock = clock
        self.pages: "OrderedDict[tuple, Page]" = OrderedDict()
        self.turns: list[Turn] = []

    @staticmethod
    def key(snap: perceive.Snapshot) -> tuple:
        return snap.hwnd, name_of(snap.title)

    def see(self, snap: perceive.Snapshot, text: str = "", skip: set[str] = frozenset()) -> None:
        """Remember what a page says. `skip`: text the agent typed itself, which proves nothing when a page repeats it."""
        if any(e.password for e in snap.elements):
            return
        k = self.key(snap)
        page = self.pages.pop(k, None) or Page(k[1])
        page.at = self.clock()
        self.pages[k] = page
        said = [e.name if e.role != "doc" else e.value for e in snap.elements if e.role in _SAYS]
        for line in [x for s in said for x in re.split(r"[\r\n]+", s)] + re.split(r"[\r\n\ufffc]+", text):
            line = re.sub(r"\s+", " ", line).strip()[:400]
            if len(line) > 1 and not any(t in line for t in skip):
                page.lines[line] = None
        while len(page.lines) > LINES:
            page.lines.popitem(last=False)
        while len(self.pages) > PAGES:
            self.pages.popitem(last=False)

    def add(self, said: str, want: str, result: str, snap: perceive.Snapshot, worked: bool, did: str = "") -> None:
        self.turns = (self.turns + [Turn(said, want, result, self.key(snap), worked, self.clock(), did)])[-TURNS:]

    def unfinished(self) -> Turn | None:
        """The last request, if it was stopped or got stuck: what "continue" means."""
        last = self.recent()[-1:]
        return last[0] if last and not last[0].worked else None

    def forget(self) -> None:
        self.pages.clear()
        self.turns = []

    def names(self) -> list[str]:
        """Names from the pages of earlier requests, for speech recognition to expect."""
        return [n for t in self.recent() for n in re.findall(r"\b[A-Z][a-z]{2,}(?: [A-Z][a-z]{2,})?\b", t.page[1])]

    def recent(self) -> list[Turn]:
        return [t for t in self.turns if self.clock() - t.at < KEEP]

    def talk(self, now: str, snap: perceive.Snapshot, budget: int = 160, here_only: bool = False) -> str:
        """The earlier requests, oldest first: where each one happened, whether that is still open, and what the page said."""
        tabs, out, told = {e.name: e for e in snap.elements if e.role == "tab"}, [], set()
        turns = self.recent()
        if here_only:  # the user went back to this place, so what was asked elsewhere would only mislead
            turns = [t for t in turns if t.page == self.key(snap)] or turns
        for t in turns:
            tab, page = tabs.get(t.page[1]), self.pages.get(t.page)
            here = self.key(snap) == t.page
            where = f"In {t.page[1][:50]!r}" + (" (in front now)" if here else f" (tab {tab.id}, behind now)" if tab else "")
            says = ""
            if page and not here and t.page not in told:  # what is in front can be read off the screen
                told.add(t.page)
                says = perceive.passages("\n".join(page.lines), f"{now} {t.want}", budget).replace("\n", "; ")
            out.append(f"- {where}: {t.want[:120]} -> {t.result[:160] if t.worked else 'NOT FINISHED: ' + t.result[:100] + (f' Done so far: {t.did[:160]}' if t.did else '')}" + (f" That page says: {says}" if says else ""))
        return "\n".join(out)

    def facts(self) -> str:
        """Everything recent pages said, to tell what was read from what was made up."""
        return " ".join(line for p in self.pages.values() if self.clock() - p.at < KEEP for line in p.lines)
