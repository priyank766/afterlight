"""Read a window as a short numbered list of controls through UI Automation.

One cached cross-process query fetches every property at once, so a full read costs tens of
milliseconds. COM is imported inside the worker thread: Qt needs the main thread to stay STA.
"""
from __future__ import annotations

import re
import sys
import time
from _ctypes import COMError
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from . import win32

ADDRESS = re.compile(r"address and search bar|enter address|address field", re.I)
ROLES = {50000: "button", 50004: "edit", 50005: "link", 50007: "item", 50011: "menuitem", 50019: "tab",
         50002: "checkbox", 50003: "combo", 50013: "radio", 50024: "treeitem", 50030: "doc",
         50031: "button", 50015: "slider", 50029: "cell", 50020: "text"}
EDITABLE = {"edit", "doc", "combo"}
GONE = (COMError, OSError, ValueError)  # the control or its app went away; COMError is not an OSError


@dataclass
class Element:
    id: int
    role: str
    name: str
    rect: tuple[int, int, int, int]
    value: str = ""
    enabled: bool = True
    password: bool = False
    focused: bool = False
    state: str = ""
    raw: Any = field(default=None, repr=False, compare=False)
    readonly: bool = False

    @property
    def center(self) -> tuple[int, int]:
        left, top, right, bottom = self.rect
        return (left + right) // 2, (top + bottom) // 2

    def line(self) -> str:
        """One row of the list. It states what a person sees at a glance, which a small model does not work out by itself."""
        role = "page" if self.role == "doc" and self.readonly else self.role  # a web page, not a place to type
        s = f"{self.id} {role} {_clip(self.name, 300 if self.role in ('text', 'ocr') else 60)!r}"
        value = self.value.removeprefix(self.name + ", ") if self.role == "item" else self.value
        if value and value != self.name and role != "page":
            s += f" = {_clip(value, 80)!r}"
        state = {"selected": "in front", "": "behind"}.get(self.state, self.state) if role == "tab" else self.state
        now = next((n for p, n in _SHOWS if self.role in ("button", "menuitem") and p.match(self.name)), "")
        flags = [f for f, on in ((state, state), (now, now), ("focused", self.focused), ("disabled", not self.enabled),
                                 ("password", self.password)) if on]
        return s + (f" [{','.join(flags)}]" if flags else "")


@dataclass
class Snapshot:
    hwnd: int
    title: str
    app: str
    rect: tuple[int, int, int, int]
    elements: list[Element]
    took_ms: float = 0.0

    def __post_init__(self) -> None:
        here(self)

    def by_id(self, i: int) -> Element | None:
        return next((e for e in self.elements if e.id == i), None)

    @property
    def sparse(self) -> bool:
        """Too few named controls to act on: a canvas, a game, or an app with no accessibility data."""
        return sum(1 for e in self.elements if e.name and e.role != "text") < 4

    def signature(self) -> tuple:
        """What the user would see. Things the vision model pointed out are ours, not the screen's."""
        return self.hwnd, self.title, tuple((e.role, e.name, e.value, e.state) for e in self.elements if e.role != "seen")

    def controls(self) -> tuple:
        """Same, without text read from pixels, which costs more to refresh."""
        return self.hwnd, self.title, tuple((e.role, e.name, e.value, e.state) for e in self.elements if e.role not in ("seen", "ocr"))


_MARKS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")  # invisible direction marks, common in dates


def _clip(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def words(s: str) -> set[str]:
    return {t for t in re.findall(r"\w+", s.lower()) if len(t) > 1}


_NUMBERS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}


def words_of(s: str) -> list[str]:
    return re.findall(r"\w+", s.lower())


def tokens(s: str) -> set[str]:
    """Words and numbers, so that "seven pm" matches "7:00 PM"."""
    return {_NUMBERS.get(t, t).removesuffix("s") for t in re.findall(r"\d+|[^\W\d]+", s.lower()) if len(t) > 1 or t.isdigit()}


# A button is named after what pressing it would do, so its name tells what is so now: true of players, calls, switches and sites alike.
_SHOWS = [(re.compile(p, re.I), now) for p, now in (
    (r"pause\b", "playing now"), (r"mute\b", "sound on now"), (r"unmute\b", "muted now"), (r"(turn|switch) off\b", "on now"), (r"(turn|switch) on\b", "off now"),
    (r"disconnect\b", "connected now"), (r"unfollow\b|following\b", "followed now"), (r"unsubscribe\b", "subscribed now"), (r"exit full ?screen\b", "full screen now"))]


def _where(url: str) -> str:
    return url.split("://")[-1].removeprefix("www.").split("#")[0].rstrip("/").lower()


def here(snap: Snapshot) -> None:
    """Mark the links that lead to the page already open, so that they are not taken for a way on."""
    url = next((_where(e.value) for e in snap.elements if address(e)), "")
    for e in snap.elements:
        if url and e.role == "link" and not e.state and _where(e.value) == url:
            e.state = "the page you are on"


def address(e: Element) -> bool:
    """A browser's address bar with a page open. The model kept typing searches into it, so it sees only which site this is."""
    return e.role == "edit" and bool(e.value) and bool(ADDRESS.search(e.name))


def heading(snap: Snapshot) -> str:
    site = next((e.value.split("://")[-1].split("/")[0] for e in snap.elements if address(e)), "")
    return f"WINDOW {_clip(snap.title, 80)!r} ({snap.app})" + (f" at {_clip(site, 60)}" if site else "")


def shown(snap: Snapshot, limit: int = 60) -> list[Element]:
    """The controls most likely to matter, in screen order. Independent of the request, so the model can
    read the screen while the user is still talking."""
    rows = [e for e in snap.elements if e.role == "item" and e.name]
    first = {id(e) for e in rows[:limit // 2]}
    repeats = Counter((e.role, e.name) for e in snap.elements)

    def score(e: Element) -> float:
        s = {"text": 0.0, "item": 1.6 if id(e) in first else 0.9, "cell": 0.8, "treeitem": 1.2}.get(e.role, 1.5)
        if e.role == "button" and (_FRAME.match(e.name) or repeats[e.role, e.name] > 2):
            s = -1.0  # window frame buttons and the same button on every column say little
        return s + (4.0 if e.focused else 0) + (1.0 if e.role in EDITABLE else 0) - (1.0 if not e.enabled else 0)

    # What the window says matters as much as its buttons: keep room for the longest passages, such as a mail body.
    prose = sorted((e for e in snap.elements if e.role == "text" and len(e.name) > 25), key=lambda e: -len(e.name))[:limit // 4]
    top = {id(e) for e in prose}
    hide = HIDE.get(snap.app) or HIDE.get(snap.title.lower())
    for e in sorted(snap.elements, key=score, reverse=True):
        if len(top) >= limit:
            break
        if score(e) < 0 or address(e) or hide and hide.match(e.name) and not e.focused:
            continue  # still there for a request that names it: see extras()
        top.add(id(e))
    return [e for e in snap.elements if id(e) in top]


_FRAME = re.compile(r"(minimi[sz]e|maximi[sz]e|restore|close|system)( \w+)?$", re.I)
_BROWSER = re.compile(r"(back|forward|reload|view site information|bookmark this tab|extensions|you|chrome|tab search|profile.*|settings and more.*|"
                      r"favorites|collections|side ?bar.*|copilot.*|google chrome|update.*)$", re.I)
HIDE = {"chrome.exe": _BROWSER, "msedge.exe": _BROWSER, "brave.exe": _BROWSER,
        "calculator": re.compile(r"(zero|one|two|three|four|five|six|seven|eight|nine|decimal separator|plus|minus|multiply by|divide by|equals|memory.*|.*memory|"
                                 r"trigonometry|functions?|.*exponent.*|.*log|pi|euler.*|.*parenthesis|.*root|square|reciprocal|absolute.*|modulo|factorial|positive.*)$", re.I)}
_WEB = ("{find} Another site: open and its name. "
        "A tab in front is the page you see; click one behind to see it. New tab: keys ctrl+t, then next. Previous page: keys alt+left.")
HOW = {  # what a person knows about an app that its control list does not say
    "explorer.exe": "open: double. Rename: click the item, keys f2, type 0 new name, keys enter. New folder: keys ctrl+shift+n, type 0 name, keys enter. "
                    "Delete: click the item, keys delete. Several items: do them one by one.",
    "notepad.exe": "type into the doc 'Text editor'; it adds a new line. Several lines: one type command per line. Save: keys ctrl+s.",
    "calculator": "type 0 52*8= types a sum; then next to read the display.",
    "chrome.exe": _WEB, "msedge.exe": _WEB, "brave.exe": _WEB, "firefox.exe": _WEB,
}


_NO = re.compile(r"(not now|no,? thanks?|no,? thank you|maybe later|later|remind me later|skip|skip for now|dismiss|(reject|decline|refuse)( all)?( cookies)?|continue without \w+( \w+)?|only necessary( cookies)?|stay in browser)\W*$", re.I)
_NOTHING = re.compile(r"\b(no|0|zero) (results?|matches|items?|products?|such|records?|entries|messages)\b|\bnothing (was )?(found|here|matches)\b|\bnot found\b|\b(could ?n.t|did ?n.t|cannot|unable to) find\b|\bno \w+ (match|found)", re.I)


def in_the_way(snap: Snapshot) -> Element | None:
    """The button that closes an offer or a notice lying over the page, when there is exactly one."""
    hits = [e for e in snap.elements if e.role in ("button", "link") and e.enabled and _NO.match(e.name.strip())]
    return hits[0] if len(hits) == 1 else None


def found_nothing(snap: Snapshot) -> bool:
    """Whether the page itself says that its search has no result."""
    return any(e.role in ("text", "item") and len(e.name) < 120 and _NOTHING.search(e.name) for e in snap.elements)


def render(snap: Snapshot, limit: int = 60) -> str:
    keep = shown(snap, limit)
    hidden = len(snap.elements) - len(keep)
    tail = f"\n(+{hidden} more controls not shown)" if hidden else ""
    how = HOW.get(snap.app) or HOW.get(snap.title.lower())
    if how and "{find}" in how:  # say only what this page really offers: told to use a search field, the model hunts for one
        box = any(e.role in ("edit", "combo") and e.enabled and not e.password and not address(e) and not ADDRESS.search(e.name) for e in snap.elements)
        how = how.replace("{find}", "search with the page's own search field, then keys enter." if box else
                          "this page has no search field. Open the link most likely to lead there, scroll, or go back a page.")
    return heading(snap) + "\n" + (f"HOW TO {how}\n" if how else "") + "\n".join(e.line() for e in keep) + tail


def extras(snap: Snapshot, task: str, limit: int = 60, n: int = 12) -> list[Element]:
    """Controls that were cut from the list but share words with the request."""
    seen, want = {id(e) for e in shown(snap, limit)}, words(task) - STOPWORDS
    hits = [(len(want & words(e.name)), e) for e in snap.elements if id(e) not in seen]
    return [e for k, e in sorted((h for h in hits if h[0]), key=lambda h: -h[0])[:n]]


def delta(old: Snapshot, new: Snapshot, limit: int = 40) -> str:
    """What changed, for appending to the prompt. A new window or a big change is sent whole."""
    if old.hwnd != new.hwnd:
        return render(new)
    a, b = {e.id: e for e in old.elements if not address(e)}, {e.id: e for e in new.elements if not address(e)}
    added = [e for i, e in b.items() if i not in a]
    gone = [i for i in a if i not in b]
    changed = [e for i, e in b.items() if i in a and e.line() != a[i].line()]
    if len(added) + len(changed) > limit:
        return render(new)
    # A page that reloads gives every control a new number. Only what was not there before is news.
    was = Counter((a[i].role, a[i].name, a[i].value, a[i].state) for i in gone)
    fresh, kept = [], []
    for e in added:
        k = (e.role, e.name, e.value, e.state)
        (kept if was[k] > 0 else fresh).append(e)
        was[k] -= 1
    lines = [f"+ {e.line()}" for e in fresh] + [f"~ {e.line()}" for e in changed]
    if kept:
        lines += ["Same as before, with new numbers:" if lines else "Nothing new. The same controls, with new numbers:"] + [e.line() for e in kept]
    if gone:
        lines.append("- " + " ".join(map(str, gone[:60])))
    if old.title != new.title:
        lines.insert(0, heading(new))
    return "\n".join(lines) or "(nothing changed on screen)"


STOPWORDS = {"the", "to", "and", "on", "in", "it", "is", "of", "for", "my", "me", "this", "that", "open", "click", "a"}
COMMON = STOPWORDS | set("what which who whom when where why how do does did are was were be been i you we they he she tell show find read about with "
                         "from at by an or then page here there these those can could please go give say much many get thi".split())


def _stem(t: str) -> str:
    return t if t.isdigit() or len(t) < 5 else re.sub(r"(ing|ed|es|s|ly)$", "", t)


def rank(texts: list[str], task: str) -> list[float]:
    """How well each text matches the request. A word that is everywhere on the page counts for little."""
    want = {_stem(t) for t in tokens(task) - COMMON}
    have = [{_stem(t) for t in tokens(x)} for x in texts]
    count = Counter(w for h in have for w in h & want)
    return [sum(1 / count[w] ** 0.5 for w in h & want) for h in have]


_FIGURE = re.compile(r"[₹$£€]|\bRs\b|\d")
_ASKS_FIGURE = re.compile(r"cheap|price|cost|expensive|how (?:much|many|tall|old|long|far|big|high)|when|most|least|top|best|compare|taller|bigger|total|kitn", re.I)


def passages(text: str, task: str, budget: int = 2200) -> str:
    """The parts of a long page that bear on the request, in reading order, plus how the page begins."""
    parts: list[str] = []
    for line in re.split(r"[\r\n\ufffc]+", text):
        line = re.sub(r"\s+", " ", line).strip()
        while len(line) > 320:
            cut = max(line.rfind(". ", 80, 320), line.rfind("; ", 80, 320))
            cut = cut + 1 if cut > 0 else line.rfind(" ", 80, 320) if line.rfind(" ", 80, 320) > 0 else 320
            parts.append(line[:cut].strip())
            line = line[cut:].strip()
        if len(line) > 2:
            parts.append(line)
    if sum(map(len, parts)) <= budget:
        return "\n".join(parts)
    score = rank(parts, task)
    if _ASKS_FIGURE.search(task):
        score = [s + 0.4 * bool(_FIGURE.search(p)) for s, p in zip(score, parts)]
    pick, used = set(), 0
    lead = [i for i, x in enumerate(parts) if len(x) > 80][:2]
    for i in lead + sorted((i for i in range(len(parts)) if score[i] > 0), key=lambda i: -score[i]):
        for j in (i, i + 1) if len(parts[i]) < 60 else (i,):  # a heading or label needs the line after it
            if j < len(parts) and j not in pick and used + len(parts[j]) < budget:
                pick.add(j)
                used += len(parts[j])
    for i in range(len(parts)):  # nothing more matches: use the room for the page from its start
        if used > budget * 0.8:
            break
        if i not in pick and used + len(parts[i]) < budget:
            pick.add(i)
            used += len(parts[i])
    return "\n".join(parts[i] for i in sorted(pick))


class UIReader:
    """Create and use on ONE thread only."""

    _used: frozenset | set = frozenset()  # numbers to skip once the counter has started over

    def __init__(self) -> None:
        sys.coinit_flags = 0  # MTA, as Microsoft advises for UIA clients
        import comtypes
        import comtypes.client

        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U

        self.U = U
        self.uia = comtypes.CoCreateInstance(U.CUIAutomation8._reg_clsid_, interface=U.IUIAutomation2, clsctx=1)
        self.uia.ConnectionTimeout = 1000  # a hung app must not hang the agent
        self.uia.TransactionTimeout = 1500
        types = None
        for t in ROLES:
            c = self.uia.CreatePropertyCondition(U.UIA_ControlTypePropertyId, t)
            types = c if types is None else self.uia.CreateOrCondition(types, c)
        visible = self.uia.CreatePropertyCondition(U.UIA_IsOffscreenPropertyId, False)
        self.cond = self.uia.CreateAndCondition(types, visible)
        self.hidden = self.uia.CreateAndCondition(types, self.uia.CreatePropertyCondition(U.UIA_IsOffscreenPropertyId, True))
        self.req = self.uia.CreateCacheRequest()
        self._ids: dict[int, dict[tuple, int]] = {}
        self._next = 0
        self.P = {n: getattr(U, f"UIA_{n}PropertyId") for n in (
            "Name", "ControlType", "BoundingRectangle", "IsEnabled", "HasKeyboardFocus", "IsPassword",
            "ValueValue", "ToggleToggleState", "SelectionItemIsSelected", "HelpText", "RuntimeId", "ValueIsReadOnly", "IsValuePatternAvailable")}
        for p in self.P.values():
            self.req.AddProperty(p)

    def _element(self, el, bounds, live: bool = False) -> Element | None:
        get = (lambda n: el.GetCurrentPropertyValue(self.P[n])) if live else (lambda n: el.GetCachedPropertyValue(self.P[n]))
        role = ROLES.get(get("ControlType"), "")
        r = el.CurrentBoundingRectangle if live else el.CachedBoundingRectangle
        wl, wt, wr, wb = bounds
        box = (max(r.left, wl), max(r.top, wt), min(r.right, wr), min(r.bottom, wb))
        password = bool(get("IsPassword"))
        name = (get("Name") or get("HelpText") or "").strip()
        value = "" if password else _MARKS.sub("", str(get("ValueValue") or "")).strip()
        state = ""
        if role in ("checkbox", "button") and get("ToggleToggleState") == 1:
            state = "on"
        elif role in ("tab", "item", "radio", "treeitem") and get("SelectionItemIsSelected") is True:
            state = "selected"
        return Element(0, role, name, box, value, bool(get("IsEnabled")), password, bool(get("HasKeyboardFocus")), state, el,
                       get("IsValuePatternAvailable") is True and get("ValueIsReadOnly") is True)

    def _id(self, hwnd: int, key: tuple) -> int:
        """Numbers stay with a control for the life of the window, so an ID the model saw earlier never
        silently points at something else."""
        table = self._ids.setdefault(hwnd, {})
        if key not in table:
            if self._next >= 9999:  # start over, skipping every number still in use
                self._ids = {h: t for h, t in self._ids.items() if h == hwnd or win32.user32.IsWindow(h)}
                self._used = {i for t in self._ids.values() for i in t.values()}
                if len(self._used) > 9000:
                    table.clear()
                    self._used = {i for t in self._ids.values() for i in t.values()}
                self._next = 0
            self._next += 1
            while self._next in self._used:
                self._next += 1
            table[key] = self._next
        return table[key]

    def restart(self) -> None:
        """Each request numbers its controls from 1. A small model misreads long numbers: with four digits it
        often picked the line above the right one."""
        self._ids, self._used, self._next = {}, set(), 0

    def new_id(self, hwnd: int, name: str) -> int:
        return self._id(hwnd, ("seen", name, time.monotonic()))

    def ocr_id(self, hwnd: int, text: str, x: int, y: int) -> int:
        return self._id(hwnd, ("ocr", text, x // 12, y // 12))

    def read(self, hwnd: int, max_elements: int = 400) -> Snapshot:
        t0 = time.perf_counter()
        elements: list[Element] = []
        for h in win32.popups(hwnd) + [hwnd]:
            try:
                self._read_into(elements, h, hwnd, max_elements)
            except GONE:  # the window closed or hung mid-read
                if h == hwnd and not elements:
                    break
        return Snapshot(hwnd, win32.title(hwnd), win32.exe_name(hwnd), win32.rect(hwnd), elements,
                        (time.perf_counter() - t0) * 1000)

    def _read_into(self, elements: list[Element], h: int, owner: int, cap: int) -> None:
        bounds, seen, files = win32.rect(h), set(), win32.exe_name(owner) == "explorer.exe"
        found = self.uia.ElementFromHandle(h).FindAllBuildCache(self.U.TreeScope_Descendants, self.cond, self.req)
        for i in range(min(found.Length, cap * 3)):
            raw = found.GetElement(i)
            e = self._element(raw, bounds)
            if e.role == "menuitem" and e.name == "System" or e.rect[2] - e.rect[0] < 3 or e.rect[3] - e.rect[1] < 3 or (not e.name and e.role not in EDITABLE | {"button"}):
                continue
            key = (e.role, e.name, e.rect)
            # A label that repeats the button it sits in adds tokens and no information.
            if key in seen or (e.role == "text" and any(p.name == e.name and _inside(e.rect, p.rect) for p in elements[-6:])):
                continue
            seen.add(key)
            if e.role == "edit" and (e.readonly or files and not e.focused):  # File Explorer shows every column of a file as a field
                row = next((p for p in reversed(elements[-3:]) if p.role == "item" and _inside(e.rect, p.rect)), None)
                if row:
                    if e.value and e.value not in f"{row.name}, {row.value}":
                        row.value = f"{row.value}, {e.value}" if row.value else e.value
                    continue
            rid = raw.GetCachedPropertyValue(self.P["RuntimeId"])
            ids, k = self._ids.setdefault(owner, {}), (tuple(rid) if rid else e.rect, e.role, e.name)
            if k not in ids and key in ids:  # some apps issue a new RuntimeId on every read
                ids[k] = ids[key]
            e.id = ids[key] = self._id(owner, k)
            # A field's caption is listed just before it under the same name, and would be mistaken for the field.
            if e.role in EDITABLE | {"checkbox", "radio"} and elements and elements[-1].role == "text" and elements[-1].name == e.name:
                elements.pop()
            elements.append(e)
            if len(elements) >= cap:
                break

    def beyond(self, hwnd: int, cap: int = 3000) -> list[Element]:
        """Controls scrolled out of view. They can be pressed without scrolling to them."""
        out: list[Element] = []
        try:
            found = self.uia.ElementFromHandle(hwnd).FindAllBuildCache(self.U.TreeScope_Descendants, self.hidden, self.req)
            for i in range(min(found.Length, cap)):
                raw = found.GetElement(i)
                e = self._element(raw, (-10**7, -10**7, 10**7, 10**7))
                if e.name and e.enabled and e.role not in ("text", "doc", "menuitem") and e.rect[2] - e.rect[0] > 2:
                    e.id = -1
                    out.append(e)
        except GONE:
            pass
        return out

    def number(self, e: Element, hwnd: int) -> None:
        rid = e.raw.GetCachedPropertyValue(self.P["RuntimeId"])
        e.id = self._id(hwnd, (tuple(rid) if rid else e.rect, e.role, e.name))

    def reveal(self, e: Element) -> None:
        try:
            p = self._pattern(e, "UIA_ScrollItemPatternId", "IUIAutomationScrollItemPattern")
            if p:
                p.ScrollIntoView()
        except GONE:
            pass

    def text(self, snap: Snapshot, limit: int = 80000) -> str:
        """Everything written in the page or document, on screen or not."""
        for e in sorted((e for e in snap.elements if e.role == "doc" and e.raw is not None), key=lambda e: -(e.rect[2] - e.rect[0]) * (e.rect[3] - e.rect[1])):
            try:
                p = self._pattern(e, "UIA_TextPatternId", "IUIAutomationTextPattern")
                got = p.DocumentRange.GetText(limit) if p else ""
                if got.strip():
                    return got
            except GONE:
                continue
        return ""

    def live(self, e: Element, hwnd: int) -> Element | None:
        """The control as it is right now, or None if it went away, moved off or became something else."""
        if e.raw is None:
            return e if win32.root(win32.foreground()) == hwnd else None
        try:
            now = self._element(e.raw, (-32768, -32768, 32767, 32767), live=True)
        except GONE:
            return None
        if now.name != e.name or now.role != e.role or not now.enabled or now.rect[2] <= now.rect[0]:
            return None
        now.id = e.id
        # Keep the part of the control that was visible inside its window.
        moved = abs(now.rect[0] - e.rect[0]) + abs(now.rect[1] - e.rect[1])
        if moved < 4:
            now.rect = e.rect
        return now

    def focused(self) -> Element | None:
        try:
            return self._element(self.uia.GetFocusedElement(), (-32768, -32768, 32767, 32767), live=True)
        except GONE:
            return None

    # ---- pattern actions: no mouse movement, work even if something covers the control
    def _pattern(self, el: Element, pid: str, iface: str):
        p = el.raw.GetCurrentPattern(getattr(self.U, pid))
        return p.QueryInterface(getattr(self.U, iface)) if p else None

    def invoke(self, el: Element) -> bool:
        """Runs at most ONE pattern: trying the next after a slow success could click twice."""
        ways = {"Invoke": ("UIA_InvokePatternId", "IUIAutomationInvokePattern", "Invoke"),
                "Toggle": ("UIA_TogglePatternId", "IUIAutomationTogglePattern", "Toggle"),
                "Select": ("UIA_SelectionItemPatternId", "IUIAutomationSelectionItemPattern", "Select")}
        order = {"checkbox": ("Toggle", "Invoke"), "radio": ("Select", "Invoke"), "tab": ("Select", "Invoke")}
        for pid, iface, call in (ways[w] for w in order.get(el.role, ("Invoke", "Toggle", "Select"))):
            try:
                p = self._pattern(el, pid, iface)
            except GONE:
                return False
            if p:
                try:
                    getattr(p, call)()
                except GONE:
                    pass  # a click that opens a modal dialog times out here although it worked
                return True
        return False

    def focus(self, el: Element) -> None:
        el.raw.SetFocus()

    def current_value(self, el: Element) -> str | None:
        try:
            p = self._pattern(el, "UIA_ValuePatternId", "IUIAutomationValuePattern")
            return p.CurrentValue if p else None
        except GONE:
            return None


def _inside(a, b) -> bool:
    return a[0] >= b[0] - 2 and a[1] >= b[1] - 2 and a[2] <= b[2] + 2 and a[3] <= b[3] + 2
