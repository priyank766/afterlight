"""Tier 0: plain commands that need no language model. English, Hinglish and Devanagari.

A rule fires only when it accounts for the whole sentence. Anything else goes to the model.
"""
from __future__ import annotations

import difflib
import re

from ..screen.apps import ALIASES, BROWSERS, SEARCH, SITE_NAMES, SITES, search_url, site, site_of
from ..screen.perceive import Element, Snapshot
from .protocol import Cmd

_LEAD = r"hey|ok|okay|um+|uh+m?|hmm+|so|arre|acch?a|please|kindly|can you|could you|will you|do one thing|just|now|zara|jara|bhai|ab|प्लीज|ज़रा|अब"
_TAIL = r"please|now|only|for me|na|ji|yaar|प्लीज|ना"
_FILLER = re.compile(rf"^(?:(?:{_LEAD})[\s,.]+)+|(?:[\s,]+(?:{_TAIL}))+$", re.I)
_DEVANAGARI = {"क्रोम": "chrome", "नोटपैड": "notepad", "यूट्यूब": "youtube", "यूट्युब": "youtube", "जीमेल": "gmail",
               "व्हाट्सएप": "whatsapp", "वॉट्सऐप": "whatsapp", "व्हाट्सऐप": "whatsapp", "कैलकुलेटर": "calculator",
               "सेटिंग्स": "settings", "सेटिंग": "settings", "गूगल": "google", "फाइल": "file explorer", "पेंट": "paint"}
# Only these names open instantly. "open the email from Rahul" and unknown apps go to the model.
_APPS = SITES | set(ALIASES) | set(ALIASES.values()) | set(_DEVANAGARI.values()) | {
    "firefox", "brave", "notepad", "settings", "paint", "whatsapp", "telegram", "slack", "outlook", "discord", "zoom",
    "spotify", "vlc", "excel", "powerpoint", "onenote", "camera", "photos", "clock", "calendar", "terminal",
    "task manager", "control panel", "snipping tool", "youtube music"}
# Names that are just as likely to mean a control in the current window.
_IN_APP = {"settings", "calendar", "camera", "photos", "store", "files", "code", "terminal", "clock"}

_KEYS = [
    (r"(?:go )?back(?: jao)?|(?:peeche|wapas) jao|पीछे जाओ|वापस जाओ", "alt+left"),
    (r"(?:go )?forward|aage jao|आगे जाओ", "alt+right"),
    (r"(?:open (?:a )?)?new tab(?: kholo)?|नया टैब(?: खोलो)?", "ctrl+t"),
    (r"close (?:this |the )?tab|(?:(?:ye|yeh) )?tab (?:band|close) kar(?:o|do| do)|(?:ये |यह )?टैब बंद कर(?:ो| दो)", "ctrl+w"),
    (r"close (?:this|(?:this |the )?window)|(?:ye|yeh|isko|window|ye window) (?:band|close) kar(?:o|do| do)|"
     r"(?:ये|यह|इसे|विंडो) बंद कर(?:ो| दो)", "alt+f4"),
    (r"(?:go to |switch to )?(?:the )?next tab", "ctrl+tab"), (r"(?:go to |switch to )?(?:the )?(?:previous|last) tab", "ctrl+shift+tab"),
    (r"(?:re-?open|open|restore|bring back) (?:the )?(?:last |recently )?closed tab|reopen (?:the )?(?:last )?tab", "ctrl+shift+t"),
    (r"undo(?: that| it| karo)?", "ctrl+z"), (r"redo(?: that| it| karo)?", "ctrl+y"),
    (r"copy(?: that| this| it| karo)?|कॉपी करो", "ctrl+c"), (r"paste(?: that| this| it| karo)?|पेस्ट करो", "ctrl+v"),
    (r"select (?:all|everything)|sab select karo", "ctrl+a"),
    (r"save(?: it| this| the file| file| karo| kar do)?|सेव करो", "ctrl+s"),
    (r"refresh(?: the page| this| karo)?|reload(?: the page)?", "f5"),
    (r"(?:press |hit )?enter(?: dabao)?", "enter"), (r"(?:press )?escape", "esc"),
    (r"show (?:the )?desktop|desktop dikhao", "win+d"),
    (r"(?:un)?mute(?: karo)?", "mute"), (r"play|pause|(?:play|pause) (?:it|music|the video|karo)", "playpause"),
    (r"next (?:song|track)|agla gaana", "nexttrack"),
    (r"(?:turn (?:the )?)?volume up|(?:awaaz|volume) (?:badhao|bada(?:o|do))|आवाज़? बढ़ाओ", "volumeup"),
    (r"(?:turn (?:the )?)?volume down|(?:awaaz|volume) (?:kam|ghata)(?: karo|o)|आवाज़? कम करो", "volumedown"),
]
# Words that make "type X" a writing request, or X a thing to be worked out rather than a label.
_COMPOSE = re.compile(r"^(?:a|an|the|some|to|down|out|up|in|into|it|this|that|what|me|his|her|their)\b|"
                      r"\b(?:about|e?mail|letter|summary|code|reply|response|message|essay|paragraph|poem|list)\b|"
                      r"(?:^|\s)(?:ek|mera|meri|apna|ko|jawab|chitthi|एक|मेरा|मेरी|अपना|को|पत्र|ईमेल|जवाब|संदेश)(?=\s|$)", re.I)
_VAGUE = re.compile(r"^(?:it|this|that|here|there|one|them|something)$|\b(?:first|second|third|last|next one|other|same)\b", re.I)
# "open chrome, no, open edge": the speaker is correcting themselves.
_CORRECTION = re.compile(r"(?:no|not|nope|sorry|wait|actually|i mean|don'?t|do not|nahi|mat|नहीं|मत)\b", re.I)
_STOP = r"stop|stop it|cancel|cancel that|never ?mind|ruko|ruk jao|bas|रुको|रुक जाओ|बस"


def clean(s: str) -> str:
    s = re.sub(r"[\"“”]", "", s).strip().rstrip(".!?।, ")
    prev = None
    while prev != s:
        prev, s = s, _FILLER.sub("", s).strip(" ,")
    return s


_HEARD = [(re.compile(p, re.I), r) for p, r in (
    (r"\bm\W?k\W?b\W?h\W?d\b", "MKBHD"),
    (r"\b(?:you|u) ?tube\b", "YouTube"), (r"\b(?:y ?t|why tee)\b", "YouTube"), (r"\bnote pad\b", "notepad"), (r"\bg mail\b", "Gmail"),
    (r"\bwhat'?s ?app\b", "WhatsApp"), (r"\bgit hub\b", "GitHub"), (r"\blinked in\b", "LinkedIn"), (r"\bcrome\b|\bgoogle crome\b", "chrome"))]


def tidy(heard: str) -> str:
    """Put right what speech recognition usually gets wrong: letters spelled out, and names split in two."""
    s = re.sub(r"\b(?:[A-Za-z][ .-]{1,2}){2,}[A-Za-z]\b", lambda m: re.sub(r"[^A-Za-z]", "", m[0]).upper(), heard)
    for pat, right in _HEARD:
        s = pat.sub(right, s)
    return s


_SITE = "|".join(re.escape(n) for n in sorted((set(SEARCH) | set(SITE_NAMES)) - {"x", "maps"}, key=len, reverse=True)) + r"|maps"
_BROWSER = r"google chrome|chrome|the browser|browser|microsoft edge|edge|brave|firefox"
_JOIN = r"\s*(?:,\s*(?:and\s+)?(?:then\s+)?|\s+(?:and then|and|then|aur)\s+)"
_HEAD = rf"(?:(?:open|start|launch|go to|switch to)\s+(?P<head>{_BROWSER}|{_SITE}){_JOIN})?"
_REST = rf"(?:{_JOIN}(?P<rest>(?:tell|open|play|show|write|read|give|click|find|take|check|copy|put|what|how|who|when|which|see|note)\b.+))?"
_FIND = r"(?:search|look up|look for|find)(?:\s+(?:for|up))?"
_WEB = [re.compile(p, re.I) for p in (
    rf"{_HEAD}{_FIND}\s+(?P<q>.+?)\s+(?:on|in|at|from)\s+(?:the\s+)?(?P<site>{_SITE}){_REST}",
    rf"{_HEAD}search\s+(?:on\s+|in\s+)?(?P<site>{_SITE})\s+for\s+(?P<q>.+?){_REST}",
    rf"(?:on|in)\s+(?P<site>{_SITE}),?\s+{_FIND}\s+(?P<q>.+?){_REST}",
    rf"{_HEAD}(?P<play>play|watch)\s+(?P<q>.+?)\s+(?:on|in|from)\s+(?P<site>{_SITE})",
    rf"(?P<site>{_SITE})\s+(?:pe|par|mein|me|पर|में)\s+(?P<q>.+?)\s+(?:(?P<play>chalao|chala do|lagao|play karo|play)|(?:search|dhundo|dhoondo|khojo|सर्च)(?:\s+(?:karo|kar do|करो))?)",
    r"google\s+(?!chrome|maps|drive|docs|sheets|photos|pay|play|meet|calendar)(?P<q>.{2,})",
    rf"{_HEAD}{_FIND}\s+(?P<q>.+?){_REST}")]
_POINTER = re.compile(r"^(?:it|this|that|them|these|the same|something|again)$|\b(?:my|this page|the page|button|icon|file|folder|tab|window)\b", re.I)


def web(s: str, snap: Snapshot | None) -> tuple[list[Cmd], str] | None:
    """Searches go straight to the site's own results page: one step, and no address bar to confuse them with."""
    for i, pat in enumerate(_WEB):
        m = pat.fullmatch(s)
        if not m:
            continue
        g = m.groupdict()
        head, q, rest = (g.get("head") or "").lower(), g["q"].strip(" .,?!"), g.get("rest") or ""
        browser = ALIASES.get(head.removeprefix("the "), head) if head else ""
        name = site(g["site"]) if g.get("site") else "google" if i == 5 else site(head) if site(head) in SEARCH else None
        if name is None:  # no site was named: search the one on screen, if it is one we know
            bar = next((e.value for e in snap.elements if e.role == "edit" and re.search(r"address", e.name, re.I)), "") if snap else ""
            name = site_of(bar) if bar else None
            if name is None and browser in BROWSERS:
                name = "google"
        if name is None or not q or _POINTER.search(q):
            return None
        first = re.search(rf"{_JOIN}(?:play|open|watch)\s+(?:the\s+)?(?:first|top)(?:\s+(?:video|one|result))?$", f"{q} and {rest}" if rest else "", re.I)
        cmds = [Cmd("open", text=search_url(name, q), n=1, options=[name, q, browser if browser in BROWSERS else ""])]
        if name == "youtube" and (g.get("play") or first):
            return cmds + [Cmd("pick", text="/watch?v=", options=[q])], ""
        return cmds, rest
    return None


def is_stop(said: str) -> bool:
    return bool(re.fullmatch(_STOP, clean(said), re.I))


def yes_no(said: str) -> bool | None:
    s = clean(said)
    if re.fullmatch(r"(?:yes|yeah|yep|sure|do it|go ahead|send it|confirm|haan?(?: karo| ji)?|theek hai|ok|okay|हाँ|हां|ठीक है)", s, re.I):
        return True
    if re.fullmatch(rf"(?:no|nope|don'?t|do not|nahi?n?|mat karo|नहीं|मत करो|{_STOP})", s, re.I):
        return False
    return None


def _app(name: str, snap: Snapshot | None, installed=()) -> str | None:
    """The app or site meant, or None when this could be something else."""
    name = re.sub(r"^(?:the|my)\s+|(?:\s+(?:ko|app|application|website|browser|को))+$", "", name.strip(), flags=re.I)
    name = _DEVANAGARI.get(name, name)
    low = name.lower()
    if low in SITE_NAMES and site(low) in SITES:  # "yt", "insta"
        return site(low)
    if len(low) > 4 and low not in _APPS and low not in installed:  # a letter or two misheard: "crome", "notpad"
        low = name = (difflib.get_close_matches(low, _APPS, 1, 0.84) or [name])[0]
        low = low.lower()
    if low in _IN_APP and snap and find(snap, low):
        return None
    return name if low in _APPS or low in installed or re.fullmatch(r"[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|in|io|ai|dev)", low) else None


def match(said: str, snap: Snapshot | None = None, installed=()) -> tuple[list[Cmd], str] | None:
    """Returns (commands, rest). `rest` is what the model still has to do, or ''."""
    s = clean(said)
    if not s:
        return None
    for pat, combo in _KEYS:
        if re.fullmatch(pat, s, re.I):
            if combo == "ctrl+s" and re.fullmatch(r"save(?: it| this| that)?", s, re.I) and snap and snap.app in BROWSERS.values() and any(e.enabled and e.role in ("button", "link") and re.match(r"save\b", e.name, re.I) for e in snap.elements):
                return None  # on a web page "save it" means the page's own button; Ctrl+S would download the page
            n = 5 if combo.startswith("volume") else 1
            return [Cmd("keys", text=combo) for _ in range(n)], ""
    m = re.fullmatch(r"(?:scroll|page|go)\s*(up|down)(?:\s+(?:a (?:little )?bit|a little|(?:some )?more|(\d+)(?: times)?))?|"
                     r"(?:thoda |aur |थोड़ा )?(?:scroll )?(neeche|niche|upar|oopar|नीचे|ऊपर)(?: scroll)?"
                     r"(?: karo| kar do| jao| करो| जाओ| स्क्रॉल करो)?", s, re.I)
    if m:
        up = (m[1] or m[3]).lower() in ("up", "upar", "oopar", "ऊपर")
        return [Cmd("scroll", text="up" if up else "down", n=max(1, min(20, int(m[2] or 5))))], ""
    if re.fullmatch(r"(?:tile|arrange|snap|pin|split)(?: up)?(?: (?:all|my|the|these|all my|all the))? (?:windows|apps)"
                    r"(?: (?:in|to|into) (?:the )?(?:4|four|all four)? ?corners)?|sab windows? (?:arrange|set) karo", s, re.I):
        return [Cmd("tile")], ""
    m = re.fullmatch(r"(?:(?:take|save|grab|capture|get)(?: me)? )?(?:a |the )?screen ?shot(?: (?:of|for) (?:this|the|my|whole|entire|full| )*(page|window|app|tab|screen|desktop))?(?: (?:lo|le lo|lelo|please))?|"
                     r"स्क्रीनशॉट(?: ले लो| लो)?", s, re.I)
    if m:
        return [Cmd("shot", text="window" if (m[1] or "").lower() in ("page", "window", "app", "tab") else "screen")], ""
    if re.fullmatch(r"(?:restore|undo|un-?tile)(?: (?:the|my))? (?:windows|tiling|layout)", s, re.I):
        return [Cmd("untile")], ""
    m = re.fullmatch(r"(?:keep|put|show|open|place|arrange|tile)\s+(.{2,80}?)\s+(?:side by side|next to each other|in (?:the )?(?:four |4 )?corners)|"
                     r"(.{2,80}?)\s+(?:ko )?(?:side by side|saath mein) (?:karo|rakho|kholo)", s, re.I)
    if m:
        names = [_app(x, None, installed) for x in re.split(r"\s*,\s*(?:and\s+)?|\s+(?:and|aur|और)\s+", m[1] or m[2])]
        return ([Cmd("tile", options=names)], "") if 2 <= len(names) <= 4 and all(names) else None
    if snap and re.fullmatch(r"close (?:all )?(?:the )?other tabs|close (?:all|every)(?: the)? tabs? (?:except|but) this(?: one)?", s, re.I):
        return [Cmd("closetab", text="others")], ""
    m = re.fullmatch(r"(?P<close>close)\s+(?:the\s+|my\s+)?(?P<x>.+?)\s+tab|(?:switch|go|move|come|take me|jump)(?:\s+back)?\s+to\s+(?:the\s+|my\s+)?(?P<go>.+?)\s+tab|"
                     r"(?:open|show|select|click)\s+(?:me\s+)?(?:on\s+)?(?:the\s+|my\s+)(?P<show>.+?)\s+tab", s, re.I)
    if m and snap:
        tab = which_tab(snap, m["x"] or m["go"] or m["show"])
        if tab or m["close"]:
            return ([Cmd("closetab" if m["close"] else "click", id=tab.id)], "") if tab else None
    where = tab_first(s, snap) if snap else None
    if where:
        return where
    found = web(s, snap)
    if found:
        return found
    if snap and re.fullmatch(r"(?:play|open|watch)\s+(?:the\s+)?(?:first|top)\s+(?:video|one|result)", s, re.I) and any(
            e.role == "edit" and site_of(e.value) == "youtube" for e in snap.elements if re.search("address", e.name, re.I)):
        return [Cmd("pick", text="/watch?v=")], ""
    first, _, rest = _split(s)
    m = re.fullmatch(r"(?:open|launch|start|go to|switch to|show me)\s+(.{2,40})", first, re.I) or \
        re.fullmatch(r"(.{2,40}?)\s+(?:kholo|khol do|khol dijiye|kholiye|open karo|open kar do|chalu karo|खोलो|खोल दो|खोलिए|ओपन करो)", first, re.I)
    if m:
        name = _app(m[1], snap, installed)
        if not name or _CORRECTION.match(rest):
            return None
        then = match(rest, None, installed) if rest else None
        if then and then[0][0].op == "open":  # "open chrome and start youtube" is one step: YouTube, in Chrome
            browser, nxt = ALIASES.get(name.lower(), name.lower()), then[0][0]
            if browser in BROWSERS and nxt.text.lower() in SITES:
                return [Cmd("open", text=nxt.text, options=["", "", browser])] + then[0][1:], then[1]
            return [Cmd("open", text=name)] + then[0], then[1]
        return [Cmd("open", text=name)], rest
    if rest:
        return None
    m = re.fullmatch(r"(?:type|write)\s+(.+?)(?:\s+here)?|(.+?)\s+(?:likho|type karo|लिखो)", s, re.I)
    if m and snap and any(e.focused and e.role in ("edit", "doc", "combo") and not e.value for e in snap.elements) \
            and not _COMPOSE.search(m[1] or m[2]):
        return [Cmd("type", id=0, text=m[1] or m[2])], ""
    m = re.fullmatch(r"(?:click|press|tap|hit|select)(?: on)?(?: the)?\s+(.+?)(?:\s+(?:button|link|tab|option))?|"
                     r"(.+?)(?:\s+(?:wala|wale|button|par|pe))*\s+(?:dabao|click karo|दबाओ|क्लिक करो)", s, re.I)
    if m and snap and not _VAGUE.search(m[1] or m[2]):
        el = find(snap, m[1] or m[2])
        if el:
            return [Cmd("click", id=el.id)], ""
    return None


def _split(s: str) -> tuple[str, str, str]:
    m = re.search(r"\s*(?:,\s*(?:and\s+)?(?:then\s+)?|\s+(?:and then|and|then|aur phir|aur|phir|और फिर|और|फिर)\s+)", s, re.I)
    return (s[: m.start()], m[0], s[m.end():]) if m else (s, "", "")


_ORDER = {w: i for i, ws in enumerate((("first", "1st", "one", "1"), ("second", "2nd", "two", "2"), ("third", "3rd", "three", "3"), ("fourth", "4th", "four", "4"),
                                       ("fifth", "5th", "five", "5"), ("sixth", "6th", "six", "6"))) for w in ws}
_TAB = re.compile(rf"(?:(?:go|switch|move|come|get|jump|take me)\s+(?:back\s+)?to|in|on|open|show(?: me)?)\s+(?:the\s+|my\s+)?(?P<name>[\w' .-]{{2,40}}?)\s+tab(?:(?:{_JOIN}|\s+)(?P<rest>.+))?|"
                  rf"(?:(?:go|switch|come|jump|take me)\s+)?back\s+to\s+(?:the\s+|my\s+)?(?P<back>[\w' .-]{{2,40}}?)(?:{_JOIN}(?P<then>.+))?", re.I)


_IN_TAB = re.compile(r"(?P<rest>.+?),?\s+(?:in|on|from)\s+(?:the\s+|my\s+)(?P<name>[\w' .-]{2,40}?)\s+tab", re.I)


def which_tab(snap: Snapshot, name: str) -> Element | None:
    """The tab meant by a place in the row, by "the other one" of two, or by its title."""
    name, tabs = name.lower().strip(), [e for e in snap.elements if e.role == "tab"]
    n = _ORDER.get(name)
    if n is not None:
        return tabs[n] if n < len(tabs) else None
    if name in ("other", "other one") and len(tabs) == 2:
        return next((e for e in tabs if e.state != "selected"), None)
    return find_tab(snap, name)


def tab_first(s: str, snap: Snapshot) -> tuple[list[Cmd], str] | None:
    """"Go back to the first tab and pause it": switching needs no model, so it happens at once and only the rest is worked out."""
    m = _TAB.fullmatch(s)
    tab = (which_tab(snap, m["name"]) if m["name"] else find_tab(snap, m["back"])) if m else None
    if tab:
        return [Cmd("click", id=tab.id)], m["rest"] or m["then"] or ""
    m = _IN_TAB.fullmatch(s)  # "play it in the first tab"
    tab = which_tab(snap, m["name"]) if m else None
    return ([Cmd("click", id=tab.id)], m["rest"]) if tab else None


def find_tab(snap: Snapshot, name: str) -> Element | None:
    """The only tab whose title has all these words, or None when there is none or several."""
    want = set(re.findall(r"\w+", site(tidy(name)).lower()))
    hits = [e for e in snap.elements if e.role == "tab" and want and want <= set(re.findall(r"\w+", e.name.lower()))]
    return hits[0] if len(hits) == 1 else None


def find(snap: Snapshot, name: str) -> Element | None:
    """Exactly one enabled control with this name, or None. Never picks between two."""
    q = re.sub(r"\W+", " ", name.lower()).strip()
    norm = lambda e: re.sub(r"\W+", " ", e.name.lower()).strip()
    live = [e for e in snap.elements if e.enabled and e.role != "text"]
    for test in (lambda n: n == q, lambda n: n.startswith(q + " ")):
        hits = [e for e in live if test(norm(e))]
        if hits:
            return hits[0] if len(hits) == 1 else None
    return None
