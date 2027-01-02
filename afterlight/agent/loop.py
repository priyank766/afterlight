"""The loop: read the screen, let the model write commands, run each one as it arrives."""
from __future__ import annotations

import difflib
import json
import queue
import re
import threading
import time
from dataclasses import replace
from pathlib import Path

from .. import model as B
from ..screen import perceive, win32
from . import reflex, safety
from ..screen.perceive import EDITABLE, Element, Snapshot
from .diary import Diary
from .protocol import CHANGES_SCREEN, FOCUSED, Cmd, LineStream, parse
from ..screen.apps import BROWSERS, HOSTS, browser_program, site_of
from .memory import Memory, Told, compared, name_of
from .recipes import Recipes, Step, bind
from .routes import Routes
from ..voice.mishearing import misheard

AMBER, GREEN = "#FFC46B", "#7DF5D0"
MAX_TURNS, MORE_TURNS = 20, 10  # for one thing to do, and for each further part of a request
STALLED = 8  # turns in a row that showed nothing new
THINK_TOKENS = 300
CARD_SECONDS = 25


def size(text: str) -> int:
    """Rough token count. Hindi costs about one token a letter, English about one per 3.5."""
    ascii_ = sum(c < "\x80" for c in text)
    return int(ascii_ / 3.5) + len(text) - ascii_


_COUNTS = re.compile(r"\b(zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
                     r"hundred|thousand|lakh|crore|total|sum|add|plus|minus|times|average|percent|calculate|convert|kitna)\b", re.I)


_FAILED = ("I got stuck", "I can't", "I cannot", "I couldn't", "I could not", "I didn't", "I did not")
_OPENS = re.compile(r"(?:please |now |also )*(?:open|show|find|look up)\b", re.I)
_SHUTS = re.compile(r"(?:please |now |also )*(?:close|shut|get rid of)\b", re.I)
_PRESSES = {"save", "add", "send", "submit", "apply", "book", "order", "buy", "pay", "delet", "delete", "remov", "remove", "download", "follow", "subscribe", "join", "post", "confirm", "creat", "create", "install", "print", "share", "upload", "register"}
_NEGATED = re.compile(r"\b(?:do ?n[o']?t|don'?t|without|never|not)\b(?:\s+\w+){1,4}")
_COUNTS_AS_DONE = {"find", "close", "point", "open", "shot", "tile", "click", "double", "right", "type", "keys", "scroll", "read", "see", "ask"}
_FUZZY = {"thing", "stuff", "something", "anything", "make", "work", "ok", "kuch", "do", "karo", "some", "one", "1", "whatever"}
_CHOOSES = re.compile(r"cheap|expensive|best|worst|most|least|top|first|second|third|last|latest|newest|oldest|next|other|any\b|random|his|her|their|which|what|how|when|where", re.I)
_UNSEEN = re.compile(r"(does|do|did|is|are)(n'?t| not) (mention|say|show|list|contain|include|have|appear|specify|there)|\bno (mention|sign) of\b|(don'?t|do not|can'?t|cannot|could ?n'?t|unable to) (see|find|know|tell|determine|locate)|not (visible|shown|listed|mentioned|specified)|no (information|mention)", re.I)
_REFERS = re.compile(r"^\W*(no|nope|not|and|also|now|then|or|instead)\b|\b(it|its|that|this|these|those|they|them|him|her|his|he|she|there|one|ones|other|another|again|same|back|"
                     r"first|second|third|last|next|wahi|phir se|dobara|usko|isko|uska|iska)\b|वही|फिर", re.I)
_COMPOSE = re.compile(r"\b(mail|e-?mail|letter|reply|message|poem|story|essay|draft|compose|song|speech|caption|post|translate|summar\w+)\b", re.I)
_FINAL = re.compile(r"^(?!.*\b(?:not|n't|never|without|ready to be|before|already)\b).*\b(sent|booked|ordered|paid|purchased)\b", re.I | re.S)
_SIGNIN = re.compile(r"\b(sign|log)( me)?[ -]?in\b|\blogin\b|password", re.I)
_WRONG = re.compile(r"^\W*(no|nope|wrong|not (that|this|it)|that'?s (not|wrong)|incorrect|galat|nahi)\b", re.I)
_QUESTION = re.compile(r"\?|\b(what|which|who|whom|whose|when|why|how|tell me|does|is it|are there|kya|kaun|kab|kitn\w+|kahan|kyu\w*|batao|summari[sz]e|explain|compare|cheapest|most|best)\b|क्या|कौन|कब|कितन|कहाँ|बताओ", re.I)
_FILL = re.compile(r"\bfill\b|\bbhar(?:o| do)\b|भर", re.I)
_SUBMIT = re.compile(r"\b(submit|register|sign up|send|book|pay|buy|order|apply|continue|enrol)\b", re.I)
_BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "vivaldi.exe", "opera.exe"}


_RESUME = re.compile(r"(?:please |ok |okay |now )*(?:continue|carry on|keep going|go on|resume|finish (?:it|that)|try again)(?: (?:with )?(?:it|that|this|the task|please))?", re.I)
_FORGET = re.compile(r"(?:please )?(?:forget|clear) (?:that|it|it all|everything|all of (?:it|that)|your memory|the memory|what i (?:said|asked))|start fresh", re.I)
_REMEMBER = re.compile(r"(?:please )?(?:remember|keep in mind)(?: that|:)?,? (?!to\b|when\b|the (?:time|day)\b)(.{4,})", re.I)
_RECALL = re.compile(r"what (?:do|did) (?:you|i ask you to) remember(?: about me)?|what have you remembered", re.I)
_ALSO = re.compile(r"(?:and |ok |okay )*(?:also|then|after that|(?:when|once) (?:you(?:'re| are)|that(?:'s| is)|it(?:'s| is)) (?:done|finished))[, ]+(?=\w)", re.I)
_DOES = r"(?:open|go|switch|search|find|play|pause|write|reply|add|send|copy|paste|close|tell|show|check|click|type|save|delete|rename|move|book|order|scroll|read|make|put|set|turn|compare|fill|select|mark|download|note|create|choose|pick|start|stop|give|take|come)"
_PARTS = re.compile(rf"\s*(?:,\s*(?:and\s+)?(?:then\s+)?|;|\.\s+|\s+(?:and then|after that|then|and)\s+)(?=(?:also |now )?{_DOES}\b)", re.I)
_CHATTER = re.compile(r"(?<!then)(?<!and)(?<!or)(?<!then )(?<!and )(?<!or )\s*\b(?:(?:please )?ask (?:me|if|for|the user|to|whether)|let me know|would you like|do you want|if you (?:want|need|would)|please (?:try|provide|let|tell)|(?:the|this|your) (?:request|task) (?:is|has been) (?:now )?(?:complete|completed|done|finished|fulfilled|satisfied))\b[^.?!]*[.?!]?", re.I)


_MUTTER = re.compile(r"\s*(?:^|(?<=[.!?] ))(?:so )?I (?:will|should|need to|have to|must) (?:not |now |just )?(?:say|press|click|repeat|try|check|stop|do)\b[^.?!]*[.?!]?", re.I)

# One button with two faces: once pressed, it offers the opposite.
_FLIPS = [(a, b) for x, y in (("play", "pause"), ("unmute", "mute"), ("unfollow", "follow"), ("unlike", "like"), ("unsave", "save"), ("turn off", "turn on"), ("disconnect", "connect")) for a, b in ((x, y), (y, x))]
# A button that would undo what was asked for: it is so already. "Pause" after "play the song" would stop it.
_UNDOES = [(re.compile(b, re.I), re.compile(w, re.I)) for b, w in (
    (r"pause\b", r"\b(play|start|watch|listen|resume)\b"), (r"mute\b", r"\bunmute\b"), (r"unmute\b", r"\bmute\b"), (r"(turn|switch) off\b", r"\b(turn|switch)\b.*\bon\b|\benable\b"),
    (r"(turn|switch) on\b", r"\b(turn|switch)\b.*\boff\b|\bdisable\b"), (r"disconnect\b", r"\bconnect\b"), (r"unfollow\b", r"\bfollow\b"), (r"unsubscribe\b", r"\bsubscribe\b"),
    (r"unlike\b|remove like\b", r"\blike\b"), (r"unsave\b|remove from saved\b", r"\bsave\b"))]
# Doing more than was asked is as wrong as doing less.
_EXTRA = re.compile(r"^(?:to )?(reply|respond|answer|send|forward|delete|buy|order|pay|book|apply|subscribe|follow|like|share|comment|submit|post|call|write)\b", re.I)
_SAME = {"reply": "repl|respon|answer|writ|tell|say|message", "respond": "repl|respon|answer|writ|tell|say|message", "answer": "", "write": "", "send": "send|sent|mail|message|tell|share|text|repl|respon|answer|writ|forward|let \\w+ know", "call": "call|ring|phone|dial",
         "post": "post|publish|tweet|share|comment", "submit": "submit|send|register|sign|appl|fill|book|order|enter|search", "order": "order|buy|get|purchase", "buy": "order|buy|get|purchase", "pay": "pay|buy|order|settle", "book": "book|reserv|order|ticket"}


def parts(want: str) -> list[str]:
    """The separate things a request asks for, in order."""
    return [p.strip(" .,") for p in _PARTS.split(want) if p.strip(" .,")]


def echoes(text: str, said: str) -> bool:
    """"the airport nearest to lonar lake" answered with "Lonar Lake Airport": the request's own words, turned round.
    Words given to be written down stand in the request in the same order."""
    words, asked = perceive.words_of(text), perceive.words_of(said)
    if not 2 <= len(words) <= 8 or not re.search(r"\b(the|what|which|who|when|where|how|my)\b", said, re.I) or _COMPOSE.search(said):
        return False
    return set(words) <= set(asked) and " ".join(words) not in " ".join(asked)


def reply(text: str) -> str:
    """What the user reads: the result, without offers and remarks to itself."""
    short = _MUTTER.sub("", _CHATTER.sub("", re.sub(r"^done[.:,]? (?=\S)", "", text.strip(), flags=re.I))).strip()
    return (short or text)[:1].upper() + (short or text)[1:]


class Stop(Exception):
    """The task was cancelled: by voice, Esc, or the user touching the mouse or keyboard."""


class Replan(Exception):
    """The screen is not what the model thought. Drop the rest of its reply and show it the truth."""


class Jobs(queue.Queue):
    def put_back(self, job) -> None:
        with self.mutex:
            self.queue.appendleft(job)
            self.not_empty.notify()


class Agent(threading.Thread):
    """All UI Automation happens on this one thread. Other threads only set events or use the queues."""

    def __init__(self, ui, brain, apps, ask_every: bool = False, log: Path | None = None, reader=None, eyes=None,
                 recipes: Recipes | None = None, routes: Routes | None = None, told: Told | None = None):
        super().__init__(daemon=True, name="agent")
        self.ui, self.brain, self.apps, self.ask_every, self.log = ui, brain, apps, ask_every, log
        self.jobs: queue.Queue = Jobs()
        self.answers: queue.Queue = queue.Queue()
        self.cancel = threading.Event()        # belongs to one request; never cleared or reused
        self.waiting: list[threading.Event] = []  # requests queued but not started
        self.card_open = self.busy = self.moved = self.talk_on_card = False
        self.card_closed = 0.0
        self.why = ""
        self.reader, self.eyes = reader, eyes
        self.snap: Snapshot | None = None
        self.base: Snapshot | None = None  # what the model has already read in advance
        self.ready = threading.Event()
        self.image: tuple[tuple, str] | None = None
        self.far: tuple[tuple, list] = ((), [])  # controls scrolled out of view, for the page they belong to
        self.reach: dict[int, tuple] = {}
        self.numbers: dict[int, tuple] = {}
        self.recipes = recipes or Recipes()
        self.routes, self.advice = routes or Routes(), []
        self.views: dict[int, Snapshot] = {}  # every window the model has been shown in this task
        self.notes: list[str] = []            # facts the model chose to keep across windows
        self.asks: list[str] = []  # what was wanted, failures included
        self.told = told or Told()
        self.cut = False  # the user started to speak while a request was running
        self.memory = Memory()  # earlier requests, where they happened and what those pages said
        self.placed: dict[int, tuple] = {}
        self.diary, self.shown = Diary(), ""  # shown: the part of the prompt that is in the problem log already
        self.on_start = lambda: None  # these two are for the app's window
        self.on_result = lambda said, message, ok: None

    # ------------------------------------------------------------ called from other threads
    def talk_started(self) -> None:
        self.talk_on_card = self.card_open
        if self.card_open:
            return  # the user is answering the card by voice
        self.cut = self.cut or self.busy
        self.halt("Listening to you")  # hands still while the user speaks; what they say decides whether the task goes on
        self.jobs.put(("prepare", None))

    def names_on_screen(self) -> list[str]:
        """Capitalised names in the front window's controls, so that speech recognition can expect them."""
        snap, out = self.snap, []
        for e in snap.elements if snap else []:
            if e.role in ("item", "link", "tab", "treeitem", "button") and e.name and not e.password:
                out += re.findall(r"\b[A-Z][a-z]{2,}(?: [A-Z][a-z]{2,})?\b", e.name.split(":")[0][:60])
        kept = [n for x in self.told.items for n in re.findall(r"\b[A-Z][a-z]{2,}(?: [A-Z][a-z]{2,})?\b", x)]
        return kept[-10:] + self.memory.names()[-10:] + out[:40]

    def heard(self, text: str) -> None:
        text = reflex.tidy(text)
        late, self.talk_on_card = self.talk_on_card and not self.card_open, False
        self.diary.add("heard", text=text, answering_a_question=self.card_open)
        cut, self.cut = self.cut, False
        more = _ALSO.match(text) if cut and not self.card_open else None
        if cut and not self.card_open and (not text or more):  # nothing was said, or something to do as well: the task goes on
            self.put("continue")
            if more:
                self.put(text[more.end():])
            else:
                self.ui.status("thinking", "I didn't catch that, so I'm going on")
            return
        if text and reflex.is_stop(text):
            self.halt("Stopped")
            self.ui.status("stopped", "Stopped", hold_ms=2500)
        elif self.card_open:
            if text:
                self.answers.put(text)
        elif late and reflex.yes_no(text) is not None:
            self.ui.status("stopped", "That question had already closed", "Nothing was done", hold_ms=3000)
        elif text:
            self.put(text)
        else:
            self.note_time({"ended": "nothing heard"})
            self.ui.status("idle", "I didn't catch that", "Hold Caps Lock and speak", hold_ms=2500)

    def put(self, text: str) -> None:
        token = threading.Event()
        self.waiting.append(token)
        self.jobs.put(("task", (text, token)))

    def human(self, kind: str) -> None:
        # A pointer nudge before the agent has touched anything is just the user's hand settling.
        # The end of a click on a card's button must not count as grabbing the mouse.
        since = time.monotonic() - self.card_closed
        if kind == "motion" and since < 1.5 or kind == "mouse" and since < 0.3:
            return
        if self.busy and not self.card_open and (self.moved or kind != "motion"):
            self.halt("Stopped. You took over.", queued=False)

    def halt(self, why: str, queued: bool = True) -> None:
        for token in list(self.waiting) if queued else []:
            token.set()
        if self.busy:
            self.why = why
            self.cancel.set()
            self.answers.put(None)

    def note_time(self, stats: dict) -> None:
        if self.log:  # timings and how it ended only: never what was said, typed or seen
            with open(self.log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), **stats}) + "\n")

    # ------------------------------------------------------------ worker
    def run(self) -> None:
        if self.reader is None:
            self.reader = perceive.UIReader()
        if self.eyes is None:
            from ..screen import eyes
            self.eyes = eyes
        if not self.apps.index:
            self.apps.build()
        self.brain.warm(B.system_part())  # once: later screens restart from this point instead of from zero
        self.ready.set()
        while True:
            kind, arg = self.jobs.get()
            if kind == "quit":
                return
            try:
                if kind == "prepare":
                    self.prepare()
                    self.follow()
                else:
                    self.do(arg)
            except Exception as e:  # one bad window must not kill the agent
                self.busy = False
                self.ui.close_card()
                self.ui.status("failed", "Something went wrong", f"{type(e).__name__}: {e}"[:160], hold_ms=6000)

    def check(self) -> None:
        if self.cancel.is_set():
            raise Stop

    def prepare(self) -> None:
        """Runs while the user is still talking: read the window and let the model read it too."""
        self.ui.clear()
        self.reader.restart()
        self.snap = self.base = self.look_at(self.target())
        self.warm()
        if self.snap.sparse and self.snap.app not in safety.BLOCKED and win32.uncovered(self.snap.hwnd):  # likely to need eyes, so have the picture read in advance as well
            img = self.picture(self.snap)
            threading.Thread(target=self.brain.warm_image, args=(img,), daemon=True).start()

    def warm(self) -> None:
        prompt = B.system_part() + B.screen_part(perceive.render(self.base))
        threading.Thread(target=self.brain.warm, args=(prompt,), daemon=True).start()

    def follow(self) -> None:
        """A browser describes a page only after being asked once, and pages go on loading. Keep up until the user stops talking."""
        end = time.monotonic() + 8
        while time.monotonic() < end:
            try:
                self.jobs.put_back(self.jobs.get(timeout=0.2))
                return
            except queue.Empty:
                pass
            now = self.reader.read(self.target())
            if now.controls() != self.base.controls():
                if not now.sparse or now.hwnd != self.base.hwnd:
                    self.snap = self.base = self.enrich(now)
                    self.warm()
            elif self.far[0] != (now.hwnd, now.title):
                self.further(now, "")  # the page has settled: list what is below the fold while there is time

    def target(self) -> int:
        fg = win32.root(win32.foreground())
        if fg and win32.pid_of(fg) != win32.kernel32.GetCurrentProcessId():
            return fg
        me = win32.kernel32.GetCurrentProcessId()
        return next((h for h in win32.list_windows() if win32.pid_of(h) != me), fg)

    def look_at(self, hwnd: int) -> Snapshot:
        return self.enrich(self.reader.read(hwnd))

    def enrich(self, snap: Snapshot) -> Snapshot:
        """Add the words visible in a window that offers no usable control list."""
        hwnd = snap.hwnd
        if snap.sparse and snap.app not in safety.BLOCKED:
            if not win32.uncovered(hwnd):  # those pixels belong to another window, perhaps a private one
                old = self.views.get(hwnd)
                snap.elements += [e for e in old.elements if e.role == "ocr"] if old else []
                return snap
            try:
                self.eyes.add_ocr(snap, self.reader.ocr_id)
            except Exception as e:
                print("ocr:", repr(e))
        return snap

    def picture(self, snap: Snapshot) -> str:
        """Current picture of the window; reused, already encoded, while its pixels are unchanged."""
        if snap.app in safety.BLOCKED:
            raise Replan("that window is private, so I won't look at it")
        if not win32.uncovered(snap.hwnd):
            raise Replan("another window is covering it, so bring it to the front with open first")
        img = self.eyes.grab(snap.rect)
        key = (snap.hwnd, img.size, hash(img.resize((96, 54)).convert("L").tobytes()))
        if not self.image or self.image[0] != key:
            self.image = key, self.eyes.for_model(img)
        return self.image[1]

    # ------------------------------------------------------------ one request
    def do(self, job) -> None:
        said, token = job if isinstance(job, tuple) else (job, threading.Event())
        t0 = time.perf_counter()
        self.why = "Stopped"
        self.cancel = token
        while not self.answers.empty():
            self.answers.get_nowait()
        self.said, self.moved, self.asked, self.picked, self.clicked = said, False, False, False, None
        self.busy = True
        if token in self.waiting:
            self.waiting.remove(token)
        self.stats = {"first_action_ms": None, "turns": 0, "tier": "model", "tokens_read": 0, "tokens_reused": 0, "tokens_written": 0}
        self.views, self.notes, self.steps, self.did, self.focus_before = {}, [], [], [], None
        self.seen, self.by_key, self.typed = "", False, None
        self.rewrote, self.reach, self.unseen, self.refused = "", {}, 0, False
        self.slow, self.lead, self.sought, self.pressed, self.wrote, self.went, self.last, self.agreed = False, "", False, set(), set(), set(), "", False
        self.numbers: dict[int, tuple] = {}  # every number given out: what it stood for, and on which page
        self.hit, self.reminded = set(), set()  # buttons pressed, by page; pages where one was called for and not pressed
        self.again, self.kind = set(), "Picture"  # windows to show in full again; what `pictured` is
        self.hunted = False  # whether this turn searched
        self.barren: set[str] = set()  # places whose own search found nothing for this request
        self.judged, self.searched, self.tried, self.want, self.part = [], [], set(), "", ""
        self.pictured, self.trouble, self.stale, self.worked, self.opened = "", "", False, None, False
        self.fg_start = win32.root(win32.foreground())
        self.t0 = t0
        try:
            self.check()
            self.on_start()
            self.ui.status("thinking", f"“{said}”")
            self.shown = ""
            self.diary.add("request", text=said)
            message = reply(self.handle(said))
            if any(s.op in ("click", "double", "type", "keys", "open") for s in self.steps):  # its own doing, seen on the last look
                message = re.sub(r"\b(is|are) already\b", r"\1 now", message)
            self.ui.close_card()
            failed = message.startswith(_FAILED)
            self.remember(said, message, not failed)
            self.ui.status("failed" if failed else "done", message or "Done", hold_ms=min(20000, 5000 + 70 * len(message)))
            self.stats["ended"] = "failed" if failed else "done"
            self.diary.add("result", text=message, worked=not failed, steps=self.did, by=self.stats["tier"])
            self.on_result(said, message or "Done", not failed)
        except Stop:
            self.ui.close_card()
            self.ui.clear()
            self.ui.status("stopped", self.why or "Stopped", hold_ms=2500)
            self.stats["ended"] = "spoken over" if self.why == "Listening to you" else "stopped"
            if self.did or self.want or self.why == "Listening to you":  # "no, make it shorter" and "continue" build on a request that was stopped halfway
                self.remember(said, self.why or "stopped", False)
            self.diary.add("stopped", text=self.why, steps=self.did)
            self.on_result(said, self.why or "Stopped", False)
        finally:
            self.busy = False
            self.stats["total_ms"] = round((time.perf_counter() - t0) * 1000)
            self.note_time(self.stats)

    def remember(self, said: str, message: str, worked: bool) -> None:
        if self.snap:
            self.note_page(self.snap)
            self.memory.add(said, self.want or said, message, self.snap, worked, "; ".join(self.did[-5:]))

    def note_page(self, snap: Snapshot, text: str = "") -> None:
        self.numbers.update({e.id: (e.role, e.name, snap.hwnd, snap.title) for e in snap.elements if e.name})
        if snap.app not in safety.BLOCKED | safety.CHAT_APPS:
            self.memory.see(snap, text, self.wrote)

    @staticmethod
    def plain(said: str) -> str:
        """One form for what was spoken and what was typed. A capital and a full stop alone changed what the model did."""
        said = re.sub(r"(?<=\d)(?=(am|pm)\b)", " ", said.strip().rstrip("."))
        first = said.split(" ")[0]
        return said if first[1:] != first[1:].lower() or re.match(r"I\b", said) else said[:1].lower() + said[1:]

    def handle(self, said: str) -> str:
        said = self.plain(said)
        if _FORGET.fullmatch(said):
            self.memory.forget()
            self.asks, self.did = [], []
            if "everything" in said.lower():
                self.told.clear()
            return "Forgotten. The next request starts fresh"
        keep = _REMEMBER.fullmatch(said)
        if keep:
            return f"I'll remember: {keep[1]}" if self.told.add(keep[1]) else "I don't keep passwords, codes or card numbers"
        if _RECALL.fullmatch(said):
            return "; ".join(self.told.items) or "You haven't asked me to remember anything yet"
        hwnd = self.target()
        hit = reflex.match(said, None, self.apps.index)
        simple = hit and self.snap and self.snap.hwnd == hwnd and all(c.op in ("scroll", "keys", "open", "tile", "untile") for c in hit[0])
        if not simple:
            fresh = self.reader.read(hwnd)  # seconds may have passed since the talk key went down
            if self.snap is None or fresh.controls() != self.snap.controls():
                self.snap = self.enrich(fresh)
        self.views[self.snap.hwnd] = self.snap
        self.note_page(self.snap)
        hit = reflex.match(said, self.snap, self.apps.index)
        note = failed = ""
        open_end = self.memory.unfinished() if _RESUME.fullmatch(said) else None
        if open_end:
            hit = None
        if hit and self.asks and [str(c) for c in hit[0]] == ["keys ctrl+z"] and not any(e.focused and e.role in safety.EDITABLE for e in self.snap.elements):
            hit = None  # "undo that" after something other than typing: Ctrl+Z would do nothing, or undo something else
        if hit:
            cmds, rest = hit
            try:
                results = [self.act(c) for c in cmds]
                if not rest:
                    self.stats["tier"] = "reflex"
                    return results[-1][:1].upper() + results[-1][1:]
                note = results[-1]
                if cmds[0].op == "click":  # the tab it is about is in front now, so only the rest is left to understand
                    said = self.plain(rest)
            except Replan as e:
                failed = f"a quick attempt did not work: {e}"
            self.refresh()
        elif open_end or self.asks and _REFERS.search(said):
            pass  # "rename it" means something else every time
        else:
            finished, note = self.replay(said)
            if finished:
                self.stats["tier"] = "recipe"
                return "Done, the same way as last time"
        went = self.snap.title if note and said != self.plain(self.said) else ""  # the tab this request itself went to
        self.beside(said)
        app, place = self.snap.app, self.place(self.snap)
        self.steps = []
        if self.routes.last and _WRONG.search(said):
            self.routes.wrong()
        want = self.want = open_end.want if open_end else self.meaning(said, went)
        if open_end:
            note = open_end.did
        self.asks = (self.asks + [want])[-3:]
        self.advice = self.routes.near(place, want)
        message, sure = self.converse(want, note, failed)
        if app not in safety.BLOCKED | safety.CHAT_APPS:
            self.routes.add(place, want, [f"{s.op} {s.name[:50]!r}" if s.name else s.op for s in self.steps
                                          if s.op in ("click", "double", "find", "open", "scroll", "read", "look")],
                            not message.startswith(_FAILED) and not _UNSEEN.search(message))
        if sure and not note and not failed and not self.asked and want == said and not _REFERS.search(said):
            self.recipes.put(said, app, self.steps)
        return message

    def meaning(self, said: str, went: str = "") -> str:
        """People build on what they just said: "no, the other one", "send it". Settle what is wanted before acting on it.
        The safety gate still goes by the user's own words, never by this."""
        if not self.asks or not _REFERS.search(said):
            return said
        talk = B.clean(self.memory.talk(said, self.snap, here_only=bool(went))) or "- " + B.clean(self.asks[-1]) + " -> did not work"
        about = self.told.about(said)
        talk += f"\n- The user told you to remember: {B.clean(about)}" if about else ""
        ask = (f"Earlier requests and results:\n{talk}\nNow the user says: {B.clean(compared(said, talk))}\n"
               "Write what the user wants now as one complete request that makes sense by itself. Replace words like it, him, that bill, the cheaper one or the other tab "
               "with the exact name they stand for. "
               "Keep every detail they said now and add no new wish. Only the request, nothing else.")
        if went:  # "go back to the first tab and add it": the place says what "it" is
            ask = f"The user has just gone to {B.clean(name_of(went))!r}, which is on the screen. Words like it, this and that mean what is there, not something from another page.\n" + ask
        if _WRONG.search(said):  # left to itself the model merges the two: "the football invoice"
            ask = (f"The user asked: {B.clean(self.asks[-1])}\nThat was the wrong one. They now say: {B.clean(said)}\n"
                   "Write the corrected request. It is the first request with one detail swapped: drop the detail that was wrong, put the new one there.")
        base = self.base if self.base and self.base.hwnd == self.snap.hwnd else self.snap
        # The wrong thing is what is on screen when someone corrects you, and seeing it brings it back into the request.
        seen = "" if _WRONG.search(said) else B.screen_part(perceive.render(base))
        out = ""
        try:  # the same beginning as the task itself, so the model reads the screen only once
            for piece in self.brain.stream(B.system_part() + seen + B.user_part(ask) + B.REPLY, self.cancel, 60, "root ::= [^\\n|]{3,200}"):
                self.check()
                out += piece
        except RuntimeError:
            return said
        return out.strip().removeprefix("The user asked:").strip(' "') or said

    def place(self, snap: Snapshot) -> str:
        """Where a route was learned: the site in a browser, otherwise the app."""
        bar = next((e.value for e in snap.elements if e.role == "edit" and perceive.ADDRESS.search(e.name)), "") if snap.app in _BROWSERS else ""
        return (bar.split("://")[-1].split("/")[0].removeprefix("www.") or snap.app).lower()

    def beside(self, said: str) -> None:
        """Show the model the other windows the user mentioned, so that "write it in the notepad file" has a target."""
        want = perceive.tokens(said) - perceive.COMMON - _FUZZY
        me, n = win32.kernel32.GetCurrentProcessId(), 0
        for h in win32.list_windows():
            if n < 2 and h != self.snap.hwnd and h not in self.views and win32.pid_of(h) != me and not win32.user32.IsIconic(h) \
                    and want & perceive.tokens(win32.title(h)) and win32.exe_name(h) not in safety.BLOCKED | safety.CHAT_APPS:
                self.views[h] = self.look_at(h)
                n += 1

    def replay(self, said: str) -> tuple[bool, str]:
        """Repeat a request that worked before without the model. Same live checks, same safety gate.
        Returns whether it finished and, if not, what it had already done."""
        app = self.snap.app
        steps = self.recipes.get(said, app)
        if not steps:
            return False, ""
        ran: list[str] = []
        first = self.snap.signature()
        try:
            for step in steps:
                self.check()
                cmd = bind(step, self.snap)
                if cmd is None:  # the control may still be loading
                    self.refresh()
                    cmd = bind(step, self.snap)
                if cmd is None:
                    raise Replan("the screen changed")
                ran.append(self.act(cmd))
                if cmd.op in CHANGES_SCREEN:
                    self.refresh()
            if self.snap.signature() != first:
                return True, ""
        except Replan:
            pass
        self.recipes.drop(said, app)
        return False, "; ".join(ran)

    def refresh(self) -> None:
        self.snap = self.settle(self.snap)
        self.views[self.snap.hwnd] = self.snap
        self.note_page(self.snap)

    def intro(self, said: str, note: str = "", failed: str = "") -> str:
        """The first message of a task: every known window, then what the model needs to remember."""
        shown = [self.snap] + [v for h, v in self.views.items() if h != self.snap.hwnd]
        base = self.base if self.base and self.base.hwnd == self.snap.hwnd else self.snap
        prompt = B.system_part() + B.screen_part(perceive.render(base))
        if base.signature() != self.snap.signature():  # keep the part already read, and add what changed
            prompt += B.screen_part("Changed since then:\n" + perceive.delta(base, self.snap))
        for v in shown[1:4]:
            prompt += B.screen_part(perceive.render(v, 30))
        more = perceive.extras(self.snap, said) + self.further(self.snap, said)
        if more:
            prompt += B.screen_part("Also in that window, further down:\n" + "\n".join(e.line() for e in more))
        if _QUESTION.search(said):
            text = self.passages(said)
            if text:
                prompt += B.screen_part("From the text of that page:\n" + text)
        ask = ""
        talk = self.memory.talk(said, base)
        if talk:
            ask += "Earlier requests" + (". If a page named here already said the answer, give it with done" if _QUESTION.search(said) else ", for reference only") + f":\n{B.clean(talk)}\n"
        names = [e.name for v in shown for e in v.elements if e.name and e.role not in ("text", "ocr")] + [t.page[1] for t in self.memory.recent()] + self.told.items
        for heard, name in misheard(self.said, names):
            ask += f"The request was spoken: {B.clean(heard)!r} may be a mishearing of {B.clean(name)!r}.\n"
        about = self.told.about(said)
        if about:
            ask += f"The user told you to remember: {B.clean(about)}\n"
        wanted = perceive.tokens(said) - perceive.COMMON
        others = [win32.title(h)[:60] for h in win32.list_windows() if h not in self.views and h != self.snap.hwnd and wanted & perceive.tokens(win32.title(h))
                  and win32.pid_of(h) != win32.kernel32.GetCurrentProcessId()][:5]
        if others:  # titles only; the model must open one to read it
            ask += "Other open windows, not shown (use open to switch): " + B.clean(" | ".join(others)) + "\n"
        if self.advice:
            ask += "Earlier here, " + B.clean("; ".join(self.advice)) + "\n"
        ask += f"REQUEST: {B.clean(said)}" + self.exactly(said) + self.signin()
        shut = perceive.in_the_way(self.snap)
        if shut:
            ask += f"\nAn offer or notice covers this page: {B.clean(shut.line())} closes it. Close it first if what is needed does not show."
        todo = parts(said)
        if len(todo) > 2:
            ask += "\nIts parts, in order: " + B.clean("; ".join(f"{i}. {p}" for i, p in enumerate(todo, 1)))
        if failed:
            ask += f"\nNote: {B.clean(failed)}"
        if note:
            ask += f"\nAlready done: {B.clean(note)}"
        if self.notes:
            ask += "\nYour notes: " + B.clean("; ".join(self.notes))
        return prompt + B.user_part(ask) + B.REPLY

    def further(self, snap: Snapshot, said: str, n: int = 10) -> list[Element]:
        """Controls scrolled out of view whose names fit the request, usable without scrolling."""
        key = (snap.hwnd, snap.title)
        if snap.app not in _BROWSERS or not any(e.role == "doc" for e in snap.elements):
            return []
        if self.far[0] != key:
            self.far = key, self.reader.beyond(snap.hwnd)
        scores = perceive.rank([e.name for e in self.far[1]], said)
        best = sorted((i for i, s in enumerate(scores) if s > 0), key=lambda i: -scores[i])[:n]
        out = [self.far[1][i] for i in sorted(best)]
        for e in out:
            self.reader.number(e, snap.hwnd)
        self.reach.update({e.id: (e, snap.hwnd) for e in out})
        return out

    def passages(self, question: str) -> str:
        try:
            text = self.reader.text(self.snap)
            self.note_page(self.snap, text)
            return perceive.passages(text, question)
        except perceive.GONE:
            return ""

    def converse(self, said: str, note: str, failed: str = "") -> tuple[str, bool]:
        """Returns the message for the user, and whether the result was confirmed on screen."""
        prompt = self.intro(said, note, failed)
        nudged = pushed = claimed = False
        went_on = False
        doubted, seen_turns, looked, hunts, idle, journal = False, {}, {}, {}, 0, [note] if note else []
        todo, at, asked, still, known = parts(said), 0, False, 0, {self.snap.signature()}
        for _ in range(MAX_TURNS + MORE_TURNS * min(4, len(todo) - 1)):
            self.check()
            if still >= STALLED:
                break
            self.stats["turns"] += 1
            before = dict(self.views)
            active, began, self.judged = self.snap, len(self.steps), []
            out, results, end = self.turn(prompt)
            self.slow = self.slow or self.stats["turns"] >= 3  # quick while the way is clear, careful from then on
            self.check()
            changed = any(c and c.op in CHANGES_SCREEN for c in map(parse, out))
            if changed or (end and end.op == "next"):
                self.refresh()
                self.reread(before)
            moved = any(h not in before or v.signature() != before[h].signature() for h, v in self.views.items())
            now = {v.signature() for v in self.views.values()}
            still, known = 0 if now - known else still + 1, known | now
            if len(todo) > 1 and self.judged:  # which part this step was for
                fit = perceive.rank(todo, f"{self.judged[0]} " + " ".join(s.name for s in self.steps[began:]))
                at = max([at] + [i for i, x in enumerate(fit) if x > 0 and x == max(fit)])
                self.part = f"Part {at + 1} of {len(todo)}"
            if end and end.op == "done" and len(todo) > 2 and at < len(todo) - 1 and not asked:
                asked = True
                results.append("check these parts, they may not be done yet: " + "; ".join(todo[at + 1:]) + ". Do what is missing, or say done if they are all done")
                end = None
            if end and end.op == "done" and self.moved and not end.text.startswith(_FAILED):
                try:
                    first = self.leaving()
                except Replan as e:
                    first = str(e)
                if first:
                    end = None
                    results.append(first)
                    self.refresh()
            self.slow = self.slow or bool(self.trouble) or changed and not moved
            doubted = doubted and not moved
            if end and end.op == "done" and self.barren and not went_on and (_UNSEEN.search(end.text) or end.text.startswith(_FAILED)) and self.elsewhere():
                went_on = True
                results.append(f"it is not in this place, but the request is not over{self.elsewhere()}. Click the one where it could be. If none could hold it, say so with done")
                end = None
            if end and end.op == "done" and self.stats["turns"] < 4 and not nudged and _UNSEEN.search(end.text) and any(e.role in ("item", "link", "tab") for e in self.snap.elements):
                nudged = True
                near = [e for e in self.snap.elements if e.role in ("item", "link", "tab") and e.name]
                score = perceive.rank([e.name for e in near], said)
                best = near[max(range(len(near)), key=score.__getitem__)] if near and max(score) > 0 else None
                results.append(f"the answer may be inside {best.id} ({best.name[:50]}): click {best.id}, then next, then answer" if best else
                               "then open the item most likely to hold the answer, and read it")
                end = None
            if end and end.op == "done" and not note and not self.moved and not _QUESTION.search(said) and not any(s.op in _COUNTS_AS_DONE for s in self.steps):
                if pushed or self.refused or failed:  # it tried, or was told
                    return end.text if end.text.startswith(_FAILED) else f"I didn't do anything. {end.text}", False
                pushed = True  # "Exported." with nothing pressed
                results.append("you have not done anything yet: give the commands, or say plainly that it is not there")
                end = None
            claim = _FINAL.search(end.text) if end and end.op == "done" and not self.agreed and not _QUESTION.search(said) else None
            if claim:  # these always need a card, so without one it did not happen
                if claimed:
                    return f"Not {claim[1].lower()}: I wrote or opened it, and left the last step to you.", False
                claimed = True
                results.append(f"it has not been {claim[1].lower()}: nothing that does that was pressed. If the user did not ask for that, say exactly what you did instead")
                end = None
            if end and end.op == "done":
                unsure = (changed or doubted) and not moved
                if not unsure or doubted:
                    return end.text + (" (I couldn't confirm it on screen.)" if unsure else ""), not unsure and self.moved
                doubted = True
                results.append("nothing visibly changed after that, so it may not have worked; check before saying done")
            if out[-1:] == ["next"] and not moved and not any(c and c.op in CHANGES_SCREEN for c in map(parse, out)):
                idle += 1
                if idle > 2:
                    return self.conclude(prompt, out, said), False
                results.append("nothing new will appear by itself. Give the next command, or say done if the request is complete")
            else:
                key = (tuple((s.op, s.name, s.text) for s in self.steps[began:]) or tuple(out), active.signature())
                seen_turns[key] = seen_turns.get(key, 0) + 1
                if self.unseen >= 2:
                    return "I can't find that on this screen.", False
                if seen_turns[key] >= 3:
                    return self.conclude(prompt, out, said), False
                if seen_turns[key] == 2:
                    results.append("you already tried exactly that and it changed nothing, so do something different or answer with done")
            if changed and not moved and not self.trouble and any(s.op in ("click", "double") for s in self.steps[began:]):
                button = any(s.op == "click" and e.role == "button" and e.name == s.name for s in self.steps[began:] for e in self.snap.elements)
                self.pressed |= {(s.name, self.snap.signature()) for s in self.steps[began:] if s.op == "click"}
                results.append("it was pressed, but nothing visible changed. Pressing it again could do it twice, so do not; if that was the last part, say done" if button else
                               "the screen is the same as before, so either it is already showing what that opens, or the click did not work")
            if self.hunted:
                self.hunted = False
                shows = self.snap.title, tuple(sorted({(e.role, e.name) for e in self.snap.elements if e.role not in safety.EDITABLE}))
                looked[shows] = looked.get(shows, 0) + 1
                if looked[shows] >= 3:  # other words for the same search, and the same list every time
                    return self.conclude(prompt, out, said), False
                site = self.place(self.snap)
                hunts[site] = hunts.get(site, 0) + 1
                if perceive.found_nothing(self.snap):
                    self.barren.add(site)
                    self.tried |= {e.name for e in self.snap.elements if e.role == "tab" and e.state == "selected"}
                    results.append(f"the search found nothing, so it is not in this place{self.elsewhere()}")
                if hunts[site] >= 4:  # new words every time, and still not it
                    return self.conclude(prompt, out, said), False
                elif hunts[site] == 2:
                    results.append(f"that is the second search in this place. If it is not here now, it is not in this place{self.elsewhere()}")
                if looked[shows] == 2:
                    results.append("searching again shows the same list, so what is wanted is one of these, or it is not here")
            elif any(s.op in ("click", "double", "open") and s.role != "button" for s in self.steps[began:]):
                hunts.clear()
            journal += [r for r in results if r and r != self.trouble]
            body = "RESULT: " + B.clean("; ".join(results) or "ok")
            if self.pictured:  # text read off a picture is as untrusted as the screen it came from
                body += f"\n<screen>\n{self.kind}: " + B.clean(self.pictured) + "\n</screen>"
                self.pictured, self.kind = "", "Picture"
            if self.snap.title != active.title:  # another page: what the request is after may be below its first screen
                more = self.further(self.snap, said)
                if _QUESTION.search(said) or len(self.views) > 1:  # a question, or looking something up for another window
                    text = self.passages(f"{said} {self.judged[0]}" if self.judged else said)
                    self.seen += " " + text
                    if text:
                        body += "\n<screen>\nFrom the text of that page:\n" + B.clean(text) + "\n</screen>"
                if more:
                    body += "\n<screen>\nFurther down that page:\n" + B.clean("\n".join(e.line() for e in more)) + "\n</screen>"
            for h, v in self.views.items():
                if h not in before:
                    body += "\n<screen>\n" + B.clean(perceive.render(v, 40)) + "\n</screen>"
                elif h in self.again:
                    self.again.discard(h)
                    body += "\n<screen>\n" + B.clean(perceive.render(v, 40)) + "\n</screen>"
                elif v is not before[h]:
                    name = f"In {v.title[:40]!r}: " if len(self.views) > 1 else ""
                    body += f"\n<screen>\n{B.clean(name + perceive.delta(before[h], v))}\n</screen>"
            body += f"\nREQUEST: {B.clean(said)}" + self.signin()  # not their words again: "the other tab" is another one by now
            if self.judged:
                now = f" The window went from {active.title[:50]!r} to {self.snap.title[:50]!r}." if self.snap.title != active.title else ""
                body += f"\nThat step was for: {B.clean(self.judged[0])}.{B.clean(now)} If the screen now has it, do not repeat the step or go further in."
                ways = [e for e in self.named_in(self.judged[0]) if e.name not in self.tried and not e.state.startswith("the page")][:3]
                if ways:
                    body += " Named in what is needed: " + B.clean("; ".join(e.line() for e in ways)) + "."
            shut = perceive.in_the_way(self.snap)
            if shut:
                body += f"\nAn offer or notice covers this page: {B.clean(shut.line())} closes it. Close it first if what is needed does not show."
            body += "\nDo what is left of the REQUEST and nothing more, or say done if all of it is done."
            if size(prompt) + size(body) > 6000:
                # Long jobs restart from the live screen plus a short journal, so a reply
                # costs the same on step 50 as on step 5.
                self.base = None
                prompt = self.intro(said, "; ".join(journal[-12:]))
            else:
                prompt += "\n".join(out) + "\n<|im_end|>" + B.user_part(body) + B.REPLY
        return self.conclude(prompt, [], said), False

    def exactly(self, want: str) -> str:
        return "" if want == self.plain(self.said) or want == self.said else f" (their words: {B.clean(self.said)})"

    def signin(self) -> str:
        return "\nThis window asks for the user's password. Only they can type it. If their sign-in is needed first, stop: done, and ask them to sign in." \
            if any(e.password for e in self.snap.elements) else ""

    def conclude(self, prompt: str, out: list[str], said: str) -> str:
        """Out of ideas: rather than a stock phrase, give the best answer so far or say what is missing."""
        question = bool(_QUESTION.search(said))
        ask = ("Stop here. Answer the request in one sentence using only what you have seen, or say exactly what you could not find."
               if question else "Stop here. Tell the user in one short sentence what is done and what is not. Do not mention commands, numbers of controls or yourself.")
        ended = prompt.removesuffix(B.REPLY) if not out else prompt + "\n".join(out) + "\n<|im_end|>"
        text = ""
        try:
            for piece in self.brain.stream(ended + B.user_part(ask) + B.REPLY, self.cancel, 90, 'root ::= [^\\n]+'):
                self.check()
                text += piece
        except RuntimeError:
            return self.stuck()
        text = text.strip()
        return text if question and text and not _UNSEEN.search(text) else f"I got stuck. {text}" if text else self.stuck()

    def reread(self, before: dict[int, Snapshot]) -> None:
        """Refresh the other windows this task uses. They need not be in front."""
        for h in list(self.views):
            if h != self.snap.hwnd and h in before:
                if win32.user32.IsWindow(h):
                    v = self.look_at(h)
                    if v.signature() != self.views[h].signature():
                        self.views[h] = v
                else:
                    self.views.pop(h)

    def stuck(self) -> str:
        return "I got stuck. Tell me the next step, or do it yourself and ask me to continue."

    def turn(self, prompt: str) -> tuple[list[str], list[str], Cmd | None]:
        """Stream one reply. Each line runs while the model is still writing the next."""
        lines, out, results = LineStream(), [], []
        self.stale, self.trouble, self.worked, self.fg_start, self.opened = False, "", None, win32.root(win32.foreground()), False
        self.diary.add("shown", text=prompt.removeprefix(self.shown) if self.shown else prompt.removeprefix(B.system_part()), window=self.snap.app)
        self.shown = prompt
        try:
            if self.slow:
                prompt = self.reason(prompt)
            for piece in self.brain.stream(prompt, self.cancel, grammar=B.GRAMMAR):
                self.check()
                for line in lines.feed(piece):
                    end = self.line(line, out, results)
                    if not self.slow and self.unsure():  # quick glance, no luck: think before touching anything
                        self.slow, self.lead, self.judged = True, self.lacking(), []
                        self.diary.add("quick look", text="\n".join(out))
                        out.clear()
                        self.count()
                        return self.turn(prompt)
                    if end:
                        return out, results, end
            if lines.flush() and not self.cancel.is_set():
                raise Replan("the reply was cut off, so its last line was not run")
        except Replan as e:
            self.trouble, self.refused = str(e), True
            results.append(self.trouble)
        finally:
            self.count()
            if out:
                self.diary.add("answer", text="\n".join(out), results=results)
        return out, results, None

    def count(self) -> None:
        """Add up what the last call to the model read and wrote, once."""
        t, self.brain.last = getattr(self.brain, "last", None) or {}, {}
        for name, k in (("tokens_read", "prompt_n"), ("tokens_reused", "cache_n"), ("tokens_written", "predicted_n")):
            self.stats[name] += t.get(k) or 0

    def unsure(self) -> bool:
        """The quick look did not find the thing itself, so this step deserves some thought."""
        return self.judged[2:] and self.judged[2] in ("similar", "none")

    def lacking(self) -> str:
        """Which of the user's own words the closest thing does not have. A small model talks itself past these."""
        need, here = self.judged[0], self.judged[1]
        stem = lambda s: {perceive._stem(t) for t in perceive.tokens(s) - perceive.COMMON}
        full = [e.line() for e in self.named_in(need)]
        have = f"These are on the screen and are named in what is needed: {'; '.join(full)}. " if full else ""
        other = self.elsewhere() if self.judged[2] == "none" and not full else ""
        if other:
            have = f"This page is about something else{other}. One of those, by its name, may be the place for this. "
        gone = [w for w in re.findall(r"[^\W_]+", need) if stem(w) and not stem(w) & stem(here)]
        if self.judged[2] != "similar" or not gone or not stem(need) & stem(here):
            return have
        return have + f"The closest thing here is {here!r}, but it does not say: {', '.join(gone)}. So it may be a different one. "

    def meant(self, cmd: Cmd) -> Element | None:
        """A small model often reads the right name and copies the wrong number. The name is the one it reasoned about."""
        if cmd.op not in ("click", "double", "type") or cmd.id == FOCUSED or not self.judged[1:]:
            return None
        el, here = self.lookup(cmd.id), " ".join(perceive.words_of(self.judged[1]))
        name = lambda e: " ".join(perceive.words_of(e.name))
        if not el or not here or name(el) and name(el) in here:
            return None
        need = perceive.tokens(self.judged[0]) - perceive.COMMON
        if need & perceive.tokens(el.name) and not need & perceive.tokens(self.judged[1]):
            return None  # it wrote down where it is, such as the tab's title, and pressed the right thing there
        same = [e for e in self.snap.elements if e.enabled and e.state != "selected" and e.role in (safety.EDITABLE if cmd.op == "type" else ("link", "item", "button", "tab", "menuitem", "radio", "checkbox", "treeitem", "edit", "combo")) and name(e) == here]
        if len(same) == 1 and el.role in ("button", "link") and same[0].role in ("edit", "combo"):
            return None  # it wrote down the field and pressed the button that goes with it
        return same[0] if len(same) == 1 else None

    def named_in(self, need: str) -> list[Element]:
        """Controls whose whole name is part of what is needed: "Size 9" for "size 9 of the white sneakers"."""
        want = perceive.tokens(need) - perceive.COMMON
        return [e for e in self.snap.elements if e.enabled and e.role in ("radio", "checkbox", "item", "link", "button", "menuitem", "combo")
                and (perceive.tokens(e.name) - perceive.COMMON) and perceive.tokens(e.name) - perceive.COMMON <= want and not safety.SEARCHY.search(e.name)][:4]

    def reason(self, prompt: str) -> str:
        """Let the model work the next step out before it commits: slower, and used when the quick answer is not good enough."""
        self.ui.status("thinking", "Working out the next step")
        self.stats["thought"] = self.stats.get("thought", 0) + 1
        start = prompt.removesuffix(B.REPLY) + B.THINK
        thought, self.lead = self.lead, ""
        start += thought
        thought = ""
        for piece in self.brain.stream(start, self.cancel, THINK_TOKENS, ""):
            self.check()
            thought += piece
        self.count()
        self.diary.add("thought", text=thought.strip())
        return start + thought.strip() + "\n</think>\n\n"

    def line(self, line: str, out: list[str], results: list[str]) -> Cmd | None:
        cmd = parse(line)
        if cmd is None:
            raise Replan(f"not a valid command: {line[:60]!r}")
        out.append(line)
        if cmd.op == "next" and self.typed and safety.SEARCHY.search(self.typed.name):
            results.append(self.act(Cmd("keys", text="enter")))  # a search was typed but not started
        if cmd.op in ("next", "done"):
            return cmd
        if cmd.op in ("need", "plan"):  # its reasoning, shown to the user
            self.ui.status("thinking", cmd.text.split(" | ")[0][:90], self.part)
            self.judged = [p.strip().removeprefix("here ") for p in cmd.text.split(" | ")]
            more = _EXTRA.match(self.judged[0])
            if more and _SAME.get(more[1].lower(), more[1].lower()[:5]) and not re.search(_SAME.get(more[1].lower(), more[1].lower()[:5]), f"{self.said} {self.want}", re.I) and not _QUESTION.search(self.want or self.said):
                raise Replan(f"the user did not ask to {more[1].lower()} anything. What they asked: {self.want or self.said}. If the screen shows that, say done")
            return None
        if cmd.op in ("click", "double") and self.judged[2:] == ["similar"] and self.same_thing(cmd):  # it said itself that this is not the one
            if self.search_field():
                self.rewrote = "find " + self.judged[0]
                cmd = Cmd("find", text=self.judged[0])
            elif cmd.id not in self.tried:
                self.tried.add(cmd.id)
                raise Replan(f"{cmd.id} was not pressed, because you said it is only similar. If opening it should lead there, say inside and click it; if not{self.untried()}")
        if cmd.op in ("type", "click", "ask", "find") and any(e.password for e in self.snap.elements) and not _SIGNIN.search(self.said):
            el = self.lookup(cmd.id) if cmd.op == "click" else None
            if cmd.op != "click" or el and _SIGNIN.search(el.name):  # signing in is the user's to do, whatever the model thinks
                return Cmd("done", text="This needs you to sign in. Do that on the page, then ask me again")
        if cmd.op == "ask" and self.judged[2:] and self.judged[2] != "exact" and not self.searched and not self.sought and perceive.tokens(self.said) - perceive.COMMON - _FUZZY:
            where = next((v for v in [self.snap, *self.views.values()] if self.search_field(v)), None)
            self.sought = True
            if self.snap.app in _BROWSERS and self.elsewhere():
                raise Replan(f"look for it yourself before asking{self.elsewhere()}. Click the one where it is most likely")
            raise Replan("look for it yourself before asking" + (f": {where.title[:40]!r} can be searched with find" if where else self.untried()))
        meant = self.meant(cmd)
        if meant:  # it named one thing and gave the number of another
            self.rewrote = str(replace(cmd, id=meant.id)) if cmd.op != "type" else f"type {meant.id} {cmd.text}"
            cmd = replace(cmd, id=meant.id)
        results.append(self.act(cmd))
        if self.rewrote:
            out[-1], self.rewrote = self.rewrote, ""
        if cmd.op == "click" and self.acted and (self.acted.role == "tab" or self.acted.role == "link" and self.snap.app in _BROWSERS):
            return Cmd("next")  # another page is coming: anything after this must be decided from what it shows
        if cmd.op == "click" and self.acted and self.acted.role == "combo":
            results[-1] += "; pick one of its choices, now listed"
            return Cmd("next")
        return cmd if cmd.op in ("open", "tile", "look", "see", "ask", "read", "shot", "find") else None

    # ------------------------------------------------------------ running one command
    def act(self, cmd: Cmd) -> str:
        self.check()
        self.searching = self.typed if cmd.op == "keys" else None  # the field typed in just before this key
        self.acted = self.typed = None
        r = getattr(self, f"_{cmd.op}")(cmd)
        el = self.acted
        self.did.append(r)
        self.hunted = self.hunted or cmd.op == "find"
        self.steps.append(Step(cmd.op, el.role if el else "", el.name if el else "", cmd.text, cmd.n))
        self.stale |= cmd.op in CHANGES_SCREEN
        self.opened |= cmd.op in ("open", "tile", "click", "double", "keys")
        if self.stats["first_action_ms"] is None:
            self.stats["first_action_ms"] = round((time.perf_counter() - self.t0) * 1000)
        return r

    def gate(self, v: safety.Verdict, rect=None) -> None:
        self.check()
        if v.level == "deny":
            raise Replan(f"not allowed: {v.reason}")
        if v.level == "confirm":
            if rect:
                self.ui.mark(rect, "", AMBER)
            yes = self.ask_card("waiting", v.reason, ["Yes", "No"], primary=True)
            self.ui.clear()
            if reflex.yes_no(yes or "") is not True:
                self.why = "Okay, I didn't do that." + (" What I typed is still there." if self.wrote else "")
                raise Stop
            self.agreed = True

    def ask_card(self, state: str, text: str, options: list[str], primary: bool = False) -> str | None:
        self.card_open = True
        try:
            while not self.answers.empty():
                self.answers.get_nowait()
            self.check()  # a stop from here on puts None in the queue, which closes the card
            self.ui.card(state, text, options, "Click, or hold Caps Lock and say it", primary)
            opened = time.monotonic()
            while True:
                got = self.answers.get(timeout=max(0.01, opened + CARD_SECONDS - time.monotonic()))
                # Nobody reads a card in under 0.35 s: this is the second half of a double-click.
                if got is None or time.monotonic() - opened > 0.35:
                    return got
        except queue.Empty:
            return None  # silence is never consent
        finally:
            self.card_open = False
            self.card_closed = time.monotonic()
            self.ui.close_card()
            if not self.cancel.is_set():
                self.ui.status("acting", f"“{self.said}”", "Move the mouse to stop")

    def scene(self, el: Element | None) -> Snapshot:
        """The dialog a control sits in, when that is a window of its own: "Yes" is judged by its question."""
        above, fg = win32.popups(self.snap.hwnd), win32.root(win32.foreground())
        if fg in above:
            return self.reader.read(fg)
        if el:
            x, y = el.center
            for h in above:
                l, t, r, b = win32.rect(h)
                if l <= x < r and t <= y < b:
                    return self.reader.read(h)
        return self.snap

    def patiently(self, fn, *args):
        """Run a slow model call without losing the ability to stop."""
        box: queue.Queue = queue.Queue()

        def go() -> None:
            try:
                box.put((fn(*args), None))
            except Exception as e:
                box.put((None, e))

        threading.Thread(target=go, daemon=True, name="vision").start()
        while True:
            self.check()
            try:
                value, error = box.get(timeout=0.02)
            except queue.Empty:
                continue
            if error:
                raise error
            return value

    def lookup(self, i: int) -> Element | None:
        """IDs are unique across windows, so an ID also says which window to work in."""
        el = self.snap.by_id(i)
        if el is None and i in self.reach:
            el, h = self.reach[i]
            self.snap = self.views.get(h, self.snap)
            return el
        if el is None:
            for v in self.views.values():
                el = v.by_id(i)
                if el:
                    self.snap = v
                    break
        return el

    def renumbered(self, i: int, back: bool = False) -> Element | None:
        """A page that is drawn again gets new numbers. The old one still says which control was meant, if only one fits now."""
        if i not in self.numbers:
            return None
        role, name, hwnd, title = self.numbers[i]
        v = self.snap if self.snap.hwnd == hwnd else self.views.get(hwnd)
        same = [e for e in v.elements if (e.role, e.name) == (role, name)] if v else []
        if len(same) == 1:
            self.snap = v
            return same[0]
        if v and v.title != title and not same:
            tab = next((e for e in v.elements if e.role == "tab" and e.state != "selected" and e.name and (e.name in title or title in e.name)), None)
            typed = any(e.role in safety.EDITABLE and e.value and not perceive.ADDRESS.search(e.name) for e in v.elements)
            if back and not tab and not typed and v.app in _BROWSERS:
                self.snap = v
                if self.leaving():
                    raise Replan("something asked for on this page was opened first; go on with the next part")
                self._keys(Cmd("keys", text="alt+left"))
                end = time.perf_counter() + 2.5
                while time.perf_counter() < end:
                    self.check()
                    self.snap = self.views[hwnd] = self.reader.read(hwnd)
                    same = [e for e in self.snap.elements if (e.role, e.name) == (role, name)]
                    if len(same) == 1 and self.reader.live(same[0], hwnd):
                        self.note_page(self.snap)
                        return same[0]
                    time.sleep(0.05)
                raise Replan(f"went back a page to look for {name[:40]!r}, which is not there")
            raise Replan(f"{i} {name[:40]!r} was on the page {title[:50]!r}, and {v.title[:50]!r} is in front now" + (f". Go there first with click {tab.id}" if tab else ""))
        return None

    def find(self, cmd: Cmd) -> Element:
        el = self.lookup(cmd.id) or self.renumbered(cmd.id, back=cmd.op in ("click", "double"))
        if el is None:
            raise Replan(f"there is no control {cmd.id}")
        if el.raw is None and self.stale:  # found in pixels, and the pixels have moved since
            raise Replan(f"{cmd.id} was read from a picture and the screen has changed since")
        now = self.reader.live(el, self.snap.hwnd)
        if now is None and not el.enabled and self.stale:
            now = self.unlocked(el)
        if now is None and not el.enabled:
            open_ = [f"{e.id} {e.role} {e.name[:40]!r}" for e in self.snap.elements if e.enabled and e.name and (e.role in ("radio", "checkbox") and e.state != "on" or e.role in ("edit", "combo") and not e.value and not safety.SEARCHY.search(e.name))][:10]
            raise Replan(f"{cmd.id} {el.name[:40]!r} is greyed out, so it cannot be pressed yet" + (f". Something has to be chosen or filled in first: {', '.join(open_)}" if open_ else ""))
        if now is None:
            raise Replan(f"control {cmd.id} is gone or changed")
        return now

    def unlocked(self, el: Element) -> Element | None:
        """Choosing a size makes "Add to cart" available a moment later, often as a new control with the same name."""
        h, end = self.snap.hwnd, time.perf_counter() + 1.0
        while time.perf_counter() < end:
            self.check()
            same = [e for e in self.reader.read(h).elements if (e.role, e.name) == (el.role, el.name)]
            if len(same) != 1:
                return None
            now = self.reader.live(same[0], h) if same[0].enabled else None
            if now:
                self.reach[now.id] = now, h
                return now
            time.sleep(0.05)
        return None

    def leaving(self, to: Element | None = None) -> str:
        """Before leaving a page the request names: was the button it was opened for pressed? "Save the flat in Aundh" takes a Save,
        and with two flats to save a small model opens the first, goes on to the second, and says that both are saved."""
        page = self.snap.title.split(" - ")[0]
        if page in self.reminded:
            return ""
        for part in parts(self.said):  # "open my october bill and then ...", and that bill is listed right here
            want = perceive.tokens(part) - perceive.COMMON - {"open", "show", "find", "look"}
            fits = [e for e in self.snap.elements if e.role in ("link", "item") and want <= perceive.tokens(e.name)] if len(want) > 1 and _OPENS.match(part) else []
            if len(fits) == 1 and fits[0].name not in self.tried and (to is None or to.name != fits[0].name) and not want <= perceive.tokens(page):
                self.reminded.add(page)
                # Told to open it first, a small model may still go on. It was asked for by name, so open it.
                return f"{self._click(Cmd('click', id=fits[0].id))}, because the request asks to {part[:60]}. Now go on with the next part"
        if _CHOOSES.search(self.said):  # "add the cheapest" means looking at some without adding them
            return ""
        stems = lambda t: {perceive._stem(w) for w in perceive.words_of(t)}
        asked = stems(_NEGATED.sub(" ", self.said))
        if not stems(page) & {perceive._stem(w) for w in perceive.tokens(self.said) - perceive.COMMON} - _PRESSES:
            return ""
        left = next((e for e in self.snap.elements if e.role == "button" and e.name and not safety.SEARCHY.search(e.name) and (self.snap.title, e.name) not in self.hit
                     and perceive._stem((perceive.words_of(e.name) or [""])[0]) in asked & _PRESSES), None)
        if left:
            self.reminded.add(page)
            raise Replan(f"not yet: {left.id} {left.name[:40]!r} on this page was not pressed, and opening {page[:40]!r} did not do it. Press it now if the request asks for it here; if not, go on")
        return ""

    def uncover(self) -> str:
        """Say no to an offer that lies over the page, when what is wanted does not show."""
        shut = perceive.in_the_way(self.snap)
        if not shut:
            return ""
        self._click(Cmd("click", id=shut.id))
        return f"{shut.name[:30]!r} closed the notice that covered this page; what was under it shows now"

    def disambiguate(self, el: Element) -> Element:
        """Two Rahuls in the inbox and the user only said "Rahul": ask, rather than trust the model to notice."""
        if el.role not in ("item", "link", "treeitem", "tab"):
            return el
        said = perceive.tokens(self.said) - perceive.STOPWORDS
        # Speech recognition misspells names ("Rahol"), so a near match counts.
        near = lambda a, b: a == b or len(a) > 3 and len(b) > 3 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.75
        exact = bool(said & perceive.tokens(el.name))  # "Asha" was heard properly, so "Shah" is not a candidate
        hits = lambda e: said & perceive.tokens(e.name) if exact else {s for s in said for x in perceive.tokens(e.name) if near(s, x)}
        mine = hits(el)
        # The whole name was spoken, so there is nothing to ask about.
        if perceive.words(el.name) - {"and"} <= perceive.words(self.said):
            return el
        same = [e for e in self.snap.elements if e.role == el.role and e.id != el.id and e.name != el.name and mine and hits(e) == mine]
        if not same or len(same) > 3 or self.picked or _CHOOSES.search(self.said):  # "the cheapest one" says how to choose
            return el
        options = [el] + same
        got = self.ask_card("asking", "Which one do you mean?", [e.name[:48] for e in options])
        self.check()
        if got is None:
            self.why = "No answer, so I stopped."
            raise Stop
        self.picked = self.asked = True
        chosen = next((e for e in options if e.name[:48] == got), None)
        if chosen:
            return chosen
        want = perceive.words(got)
        best = max(options, key=lambda e: len(want & perceive.words(e.name)))
        if not want & perceive.words(best.name):
            raise Replan(f"the user answered: {got}")
        return best

    def front(self) -> None:
        """Input goes to whatever window is in front, so make sure that is the one we read."""
        fg = win32.root(win32.foreground())
        if fg == self.snap.hwnd or (fg and win32.pid_of(fg) == win32.pid_of(self.snap.hwnd) and fg in win32.popups(self.snap.hwnd)):
            return
        # Switching to another window of this task is expected; anything else in front is a surprise.
        if (self.moved and fg not in self.views) or not win32.focus(self.snap.hwnd):
            raise Replan("a different window came to the front")

    def hands_off(self) -> None:
        """Ctrl may still be down from the talk key, which would turn a scroll into a zoom and Enter into Send."""
        end = time.perf_counter() + 2
        while win32.modifiers_held():
            self.check()
            if time.perf_counter() > end:
                raise Replan("a key is being held down")
            time.sleep(0.01)

    def _press(self, el: Element, button: str = "left", count: int = 1) -> None:
        l, t, r, b = self.snap.rect
        if el.raw is not None and not (l <= el.center[0] < r and t <= el.center[1] < b):
            self.reader.reveal(el)
            time.sleep(0.25)  # smooth scrolling
            el = self.reader.live(el, self.snap.hwnd) or el
        x, y = el.center
        own = win32.owner_at(x, y)
        if own != self.snap.hwnd and own not in win32.popups(self.snap.hwnd):
            raise Replan(f"control {el.id} is covered by another window")
        self.hands_off()
        self.check()
        self.moved = True
        self.worked = self.snap.hwnd
        win32.click(x, y, button, count)

    def _click(self, cmd: Cmd) -> str:
        el = self.find(cmd)
        if el.role == "text" and not perceive.tokens(el.name) & (perceive.tokens(self.said) - perceive.COMMON):
            after = self.snap.elements[self.snap.elements.index(el) + 1:] if el in self.snap.elements else []
            near = [f"{e.id} {e.role} {e.name[:40]!r}" for e in after[:4] if e.role in ("button", "link", "item", "checkbox", "radio") and e.name and e.enabled]
            raise Replan(f"{el.id} is only text and cannot be pressed. " + (f"What follows it: {', '.join(near)}" if near else "If it is not listed, use look, or say it is not there"))
        if el.name == "New Tab" and self.went:
            raise Replan(f"already opened for this request, in a tab of its own: {', '.join(site_of(u) or u for u in self.went)}. open makes its own new tab; if nothing else is left, say done")
        if el.role == "doc" and el.readonly:
            raise Replan(f"{el.id} is the whole page; click something in it by its own number, or use look and describe it")
        if cmd.op != "right":
            el = self.disambiguate(el)
        if el.role == "tab" and cmd.op == "click" and any(_SHUTS.match(p) and perceive.tokens(p) & perceive.tokens(el.name) - perceive.COMMON for p in parts(self.said)):
            return self._close(replace(cmd, op="close"))  # "close the news tab": the only thing asked of that tab
        if cmd.op == "click" and el.role in ("link", "tab") and el.state != "selected":
            first = self.leaving(el)
            if first:
                return first
        if el.role == "tab" and el.state == "selected" and cmd.op == "click" and perceive.in_the_way(self.snap):
            return self.uncover()
        if el.role == "tab" and el.state == "selected" and cmd.op == "click":
            if win32.root(win32.foreground()) != self.snap.hwnd:  # its window is behind another one
                self.front()
                self.again.add(self.snap.hwnd)
                return f"{el.name[:40]!r} is in front now"
            raise Replan(f"{el.name[:40]!r} is already the tab in front, so go on with the next part; close {el.id} would close it")
        asked = f"{self.said} {self.want}"
        if el.role in ("button", "checkbox") and any(b.match(el.name) and w.search(asked) and not re.search(rf"\b{re.escape(el.name.split(' ')[0])}", asked, re.I) for b, w in _UNDOES):
            need = perceive.tokens(asked) - perceive.COMMON
            right = [e for e in self.snap.elements if e.role in ("item", "link", "row", "cell", "treeitem") and e.enabled and len(perceive.tokens(e.name) & need) >= min(2, len(need))]
            raise Replan(f"{el.name[:40]!r} was not pressed: something is on already, and pressing it would stop that. " +
                         (f"What was asked for is opened with click {right[0].id} ({right[0].name[:40]!r})" if right else "If it is the right one, say done; if not, open the right one"))
        flipped = next(((a, b) for a, b in _FLIPS if el.role == "button" and el.name.lower().startswith(a) and any(n.lower().startswith(b) for _, n in self.hit)), None)
        if flipped and asked.lower().rfind(flipped[0]) <= asked.lower().rfind(flipped[1]):
            raise Replan(f"{el.name[:40]!r} was not pressed: {flipped[1]!r} was pressed already and worked, which is why the button now says {el.name[:20]!r}. Pressing it would undo that; go on, or say done")
        press = (el.name, self.snap.signature())
        if el.role == "button" and el.name and press in self.pressed:
            raise Replan(f"{el.name[:40]!r} was already pressed and the screen has not changed since. Pressing it again could do it twice. If that was the last part, say done and that nothing on screen confirmed it")
        verdict = safety.check(cmd, el, self.scene(el), self.said, self.ask_every)
        if verdict.level == "confirm" and _FILL.search(self.said) and _SUBMIT.search(el.name) and not _SUBMIT.search(self.said):
            raise Replan(f"the user only asked to fill this in, so {el.name[:40]!r} was not pressed; say done once every field is right")
        self.gate(verdict, el.rect)
        again = el.name in self.tried and el.role in ("link", "item") and self.judged[2:] and self.judged[2] in ("similar", "none")
        if again:
            raise Replan(f"{el.name[:40]!r} was opened before and is not it{self.untried()}")
        self.tried.add(el.name)
        self.hit.add((self.snap.title, el.name))
        el = self.acted = self.clicked = self.find(Cmd(cmd.op, id=el.id))  # it may have moved while the card was open
        if cmd.op == "click" and self.snap.app == "explorer.exe" and el.role == "item" and re.search(r"\b(open|kholo|khol|show|go to|go into|enter)\b|खोल", self.said, re.I):
            cmd = replace(cmd, op="double")  # one click only selects a file or folder
        self.ui.status("acting", f"Clicking {el.name[:40]}", "Move the mouse to stop")
        f = self.reader.focused()
        self.focus_before, self.by_key = (f.role, f.name, f.rect) if f else ("", "", None), False
        self.check()
        done = False
        if cmd.op == "click" and el.raw is not None and el.role in ("button", "link", "menuitem", "tab", "checkbox", "radio"):
            # Press it through Windows directly: no pointer travel, and it works in a window behind others.
            self.moved = True
            self.worked = self.snap.hwnd
            done = self.reader.invoke(el)
        if not done:
            self.front()
            el = self.find(Cmd(cmd.op, id=el.id))
            self._press(el, "right" if cmd.op == "right" else "left", 2 if cmd.op == "double" else 1)
        time.sleep(0.03)
        if el.role == "tab":
            return f"{el.name[:40]!r} is now the tab in front"
        return {"double": "double-clicked", "right": "right-clicked"}.get(cmd.op, "clicked") + f" {el.name[:40]}"

    _double = _right = _click

    def _type(self, cmd: Cmd) -> str:
        if cmd.id == FOCUSED and self.snap.title == "Calculator" and re.fullmatch(r"[\d\s.+*/%()=-]+", cmd.text):
            self.front()  # it has no text field, but takes the keys directly
            self.hands_off()
            self.check()
            self.moved, self.worked = True, self.snap.hwnd
            win32.press("esc")
            win32.type_text(cmd.text.replace(" ", ""), self.cancel.is_set)
            return "typed the sum"
        el = self.new_focus() if cmd.id == FOCUSED else self.find(cmd)
        if perceive.ADDRESS.search(el.name) and not re.search(r"\b(google|search)\b", self.said, re.I):
            site = self.apps.resolve(cmd.text)
            if site and site[0] == "url":  # the name of a site, typed as an address, would only search the web for that word
                cmd = replace(cmd, text=site[2])
        box = self.search_field()
        if box and el.id == box.id and self.place(self.snap) in self.barren and self.elsewhere():
            raise Replan(f"not searched: this place found nothing before, and other words will not change that{self.elsewhere()}. Click one of them, or say it could not be found")
        # Writing in a document adds to it. Replacing what is there needs the user to have said so.
        shell = self.snap.app in safety.TERMINALS
        add = shell or el.role == "doc" and bool(el.value) and not re.search(r"\b(replace|rewrite|change|overwrite|instead|badlo)\b|बदल", self.said, re.I)
        judged = replace(el, value="") if add else el
        self.known(cmd.text)
        if el.role == "doc" and not shell and echoes(cmd.text, self.said):
            raise Replan(f"{cmd.text[:60]!r} is only the request in other words, not the answer to it. Look the answer up first{self.sources()}")
        if el.role not in safety.EDITABLE:
            free = [f"{e.id} {e.role} {e.name[:40]!r}" for e in self.snap.elements if e.role in safety.EDITABLE and e.enabled and not e.password and not perceive.ADDRESS.search(e.name)][:4]
            raise Replan(f"{el.id} {el.name[:40]!r} is a {el.role}, not a text field. " + (f"The fields here: {', '.join(free)}" if free else f"This page has no field of its own; use click {el.id} to press it"))
        first = safety.check(cmd, judged, self.snap, self.said, self.ask_every)
        self.gate(first, el.rect)
        if cmd.id != FOCUSED:
            el = self.find(cmd)  # it may have moved while the card was open
        self.front()
        if el.role == "combo" and el.raw is not None:
            picked = self.choose(el, cmd.text)
            if picked:
                return picked
        self.ui.status("acting", "Typing", "Move the mouse to stop")
        if cmd.id != FOCUSED and not self.focus_in(el):
            try:
                self.reader.focus(el)
            except perceive.GONE:
                pass
            if not self.focus_in(el):
                self._press(el)
                time.sleep(0.05)
        f = self.focus_in(el)
        if not f:
            raise Replan(f"could not put the cursor in {el.name[:40] or 'that field'}")
        # The cursor may sit in a field inside the one that was named; judge the one that gets the text.
        v = safety.check(cmd, replace(f, value="") if add else f, self.snap, self.said)
        if v.level == "deny" or v.level != first.level and v.level == "confirm":
            self.gate(v, f.rect)
            self.front()
            if not self.focus_in(el):
                raise Replan("the cursor moved while I was asking")
        self.check()
        self.moved = True
        home = win32.root(win32.foreground())
        lost = lambda: win32.root(win32.foreground()) != home
        self.hands_off()
        self.worked = self.snap.hwnd
        if add and not shell:
            win32.press("ctrl+end")
            chat = self.snap.app in safety.CHAT_APPS or safety.COMPOSE.search(el.name)
            win32.type_text(" " if chat else "\n")
        elif not shell and (el.value or f.value):
            win32.press("ctrl+a")
        win32.type_text(cmd.text, lambda: self.cancel.is_set() or lost())
        self.check()
        if lost():
            raise Replan("another window came to the front, so typing stopped partway")
        time.sleep(0.03)
        self.typed = f
        self.hunted = self.hunted or bool(box and el.id == box.id) or bool(safety.SEARCHY.search(f.name))
        self.wrote.add(cmd.text)
        self.last = cmd.text
        want = re.sub(r"\s+", "", cmd.text)
        end = time.perf_counter() + 0.5  # browsers report the new text a moment after it appears
        while (now := self.reader.current_value(el)) is not None and want not in re.sub(r"\s+", "", now) and time.perf_counter() < end:
            time.sleep(0.02)
        if now is not None and want not in re.sub(r"\s+", "", now):
            self.pictured = f"the field now shows {now[:80]!r}"
            return "typed, but the field does not show that text"
        message = self.snap.app in safety.CHAT_APPS or safety.COMPOSE.search(el.name) or _COMPOSE.search(self.said)  # whether to send is the user's call
        return "typed the text" if f.role != "edit" or message else "typed the text; it is only in the field so far, nothing has been done with it yet"

    def known(self, text: str) -> None:
        """A small model fills gaps with invented numbers. Any number it types must have been seen or said."""
        plain = lambda s: re.sub(r"(?<=\d)[,\s](?=\d)", "", s)
        source = plain(" ".join([self.said, *self.told.items, *self.notes, self.seen] + [f"{e.name} {e.value}" for v in [self.snap, *self.views.values()] for e in v.elements
                                   if e.role != "tab" and not any(w in e.value for w in self.wrote)]  # its own guess, typed into a search box, is no proof
                                + [self.memory.facts()] + [f"{t.said} {t.result}" for t in self.memory.recent()]))
        for fact in re.findall(r"[\w.+-]+@[\w-]+(?:\.\w+)+|(?:https?://|www\.)\S+", text):
            if fact.lower() not in source.lower():
                raise Replan(f"{fact} is made up: the user did not say it and no screen has shown it. If only the user knows it, stop and ask them")
        if not _COMPOSE.search(self.said):  # a letter is the model's to word; a fact is not
            told = set(perceive.words_of(source))
            for name in re.findall(r"(?<=[a-z,:] )[A-Z][a-z]{3,}", text) + re.findall(r"^([A-Z][a-z]{3,}) [A-Z]", text):
                if name.lower() not in told:
                    raise Replan(f"{name} is from your memory: the user did not say it and no screen has shown it. Look it up first{self.sources()}")
        if _COUNTS.search(self.said):
            return  # spoken as words, or a sum to work out
        for n in re.findall(r"\d{2,}(?:\.\d+)?", plain(text)):
            if n not in source:
                raise Replan(f"{n} is made up: no screen has shown it. What the request needs first is the real value{self.sources()}")

    def sources(self) -> str:
        """Where a missing fact could come from: the other windows of this task and how to search them."""
        out = []
        for v in self.views.values():
            if v.app not in ("notepad.exe",) and v.hwnd != self.snap.hwnd:
                ways = [e for e in v.elements if e.role in ("edit", "combo", "link") and e.name and not perceive.ADDRESS.search(e.name)][:5]
                out.append(f"{v.title[:40]!r}: " + ", ".join(e.line() for e in ways))
        return ". Get it from " + "; ".join(out) if out else ""

    def choose(self, el: Element, text: str) -> str | None:
        """Pick from a drop-down that has no text cursor: with the list focused, typing selects by name."""
        try:
            self.reader.focus(el)
        except perceive.GONE:
            return None
        time.sleep(0.03)
        if self.focus_in(el):
            return None  # an editable box: type into it like any other field
        f = self.reader.focused()
        if not f or not perceive._inside(f.rect, el.rect):
            return None
        self.hands_off()
        self.check()
        self.moved, self.worked = True, self.snap.hwnd
        had = {(e.role, e.name) for e in self.reader.read(self.snap.hwnd).elements}
        win32.press("alt+down")  # opens the list, so the user's words can be matched to its real choices
        choices, end = [], time.perf_counter() + 0.8
        while not choices and time.perf_counter() < end:
            time.sleep(0.04)
            choices = [e.name for e in self.reader.read(self.snap.hwnd).elements if e.role == "item" and (e.role, e.name) not in had]
        want = perceive.tokens(text)
        best = max(choices, key=lambda c: (c.lower() == text.lower(), len(want & perceive.tokens(c)), -len(c)), default="")
        self.check()
        if not want & perceive.tokens(best) and best.lower() != text.lower():
            win32.press("esc")
            raise Replan(f"{el.id} has no choice {text[:30]!r}. Its choices: {' | '.join(choices[:12])}"[:300])
        win32.type_text(best, self.cancel.is_set)
        win32.press("enter")
        end = time.perf_counter() + 0.5
        while time.perf_counter() < end:
            now = self.reader.live(el, self.snap.hwnd)
            if now and best.lower() in (now.value or now.name).lower():
                return f"chose {best[:40]}"
            time.sleep(0.03)
        raise Replan(f"{el.id} still does not show {best[:40]!r}")

    def focus_in(self, el: Element) -> Element | None:
        """The control that has the cursor, if it is this field or one inside it."""
        f = self.reader.focused()
        if not f or f.role not in EDITABLE or f.readonly:  # a web page itself is a read-only document
            return None
        x, y = el.center
        same = (f.name, f.role) == (el.name, el.role) and f.rect[0] <= x <= f.rect[2] and f.rect[1] <= y <= f.rect[3]
        return f if same or perceive._inside(f.rect, el.rect) else None

    def new_focus(self) -> Element:
        """The field that took focus after the last click, waiting for it to appear."""
        before, self.focus_before = self.focus_before, None
        end = time.perf_counter() + (1.5 if before else 0.2)
        while True:
            self.check()
            f = self.reader.focused()
            if f and f.role in EDITABLE and not f.readonly and win32.pid_of(win32.root(win32.foreground())) == win32.pid_of(self.snap.hwnd):
                clicked = self.clicked is not None and self.clicked.role in EDITABLE and self.focus_in(self.clicked)
                if (f.role, f.name, f.rect) != before or clicked:
                    return f
            if time.perf_counter() > end:
                if self.by_key and f and f.role in EDITABLE and not f.readonly:
                    return f  # that key was an edit or a move inside the field, not something that opens one
                raise Replan("no text field opened after that")
            time.sleep(0.03)

    def _keys(self, cmd: Cmd) -> str:
        try:
            win32.parse_keys(cmd.text)
        except ValueError as e:
            raise Replan(str(e))
        self.front()
        who = lambda f: (f.role, f.name, f.rect) if f else None
        focus = self.reader.focused()
        if safety.check(cmd, None, self.snap).level != "allow":
            # Enter means something else once a dialog has opened, so judge it on the window as it is now.
            self.snap = self.views[self.snap.hwnd] = self.reader.read(self.snap.hwnd)
        v = safety.check(cmd, focus, self.scene(focus), self.said, self.ask_every)
        self.gate(v)
        if v.level == "confirm":
            self.front()
            if who(self.reader.focused()) != who(focus):
                raise Replan("the cursor moved while I was asking, so I did not press it")
        self.hands_off()
        self.check()
        self.moved = True
        self.worked = self.snap.hwnd
        self.focus_before, self.by_key = who(focus) or ("", "", None), True  # F2 and Ctrl+Shift+N open a field too
        searched = self.last if cmd.text == "enter" and self.searching and safety.SEARCHY.search(self.searching.name) else ""
        win32.press(cmd.text)
        time.sleep(0.03)
        if searched:
            return f"pressed enter; the search for {searched[:40]!r} is done, and the screen now shows what it gave"
        return f"pressed {cmd.text}"

    def _scroll(self, cmd: Cmd) -> str:
        self.front()
        l, t, r, b = self.snap.rect
        self.hands_off()
        self.moved = True
        win32.scroll(cmd.n if cmd.text == "down" else -cmd.n, (l + r) // 2, (t + b) // 2)
        time.sleep(0.05)
        return f"scrolled {cmd.text}"

    def _wait(self, cmd: Cmd) -> str:
        self.cancel.wait(cmd.n / 1000)
        self.check()
        return "waited"

    def _point(self, cmd: Cmd) -> str:
        el = self.find(cmd)
        self.ui.mark(el.rect, cmd.text, GREEN)
        return f"pointed at {el.name[:40]}"

    def _note(self, cmd: Cmd) -> str:
        self.notes = (self.notes + [cmd.text[:200]])[-8:]
        return "noted"

    def _tile(self, cmd: Cmd) -> str:
        """Two halves, or up to four corners. Reads every window, so the next reply can use all of them."""
        wins = []
        if not cmd.options:
            me = win32.kernel32.GetCurrentProcessId()
            wins = [h for h in win32.list_windows() if win32.pid_of(h) != me and not win32.user32.IsIconic(h)][:4]
        for name in cmd.options:
            h = self.window_named(name, wins)
            if h is None:
                self._open(Cmd("open", text=name))
                h = self.target()
            if h not in wins:
                wins.append(h)
        if len(wins) < 2:
            raise Replan("there is only one window to arrange")
        self.moved = True
        for h, box in zip(wins, win32.corners(len(wins), win32.work_area())):
            self.check()
            self.placed.setdefault(h, (win32.rect(h), win32.zoomed(h)))
            win32.place(h, box)
        time.sleep(0.15)
        for h in wins:
            self.views[h] = self.look_at(h)
        self.snap = self.views.get(self.target(), self.views[wins[0]])
        return f"arranged {len(wins)} windows"

    def _untile(self, cmd: Cmd) -> str:
        if not self.placed:
            raise Replan("no window layout to restore")
        for h, (box, full) in self.placed.items():
            if win32.user32.IsWindow(h):
                win32.maximize(h) if full else win32.place(h, box)
        self.placed = {}
        return "put the windows back"

    def window_named(self, name: str, taken: list[int]) -> int | None:
        q = name.lower().strip()
        app = self.apps.resolve(name)
        real = app[1].lower() if app else q
        for h in win32.list_windows():
            t = win32.title(h).lower()
            if h not in taken and any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", t) for n in (real, q)):
                return h
        return None

    def window_like(self, name: str) -> int | None:
        """An open window the user could mean by this name, such as "prices note" for "prices-test.txt - Notepad"."""
        want = perceive.tokens(name) - perceive.COMMON - {"app", "window", "file"}
        for h in win32.list_windows():
            if h != self.snap.hwnd and want and want <= perceive.tokens(win32.title(h)) and win32.exe_name(h) not in safety.BLOCKED | safety.TERMINALS:
                return h
        return None

    def tab_like(self, name: str) -> Element | None:
        """The one tab of this window that the name fits, whole or in part."""
        want = perceive.tokens(name) - perceive.COMMON - {"tab", "page", "site", "website"}
        hits = [e for e in self.snap.elements if e.role == "tab" and want and want <= perceive.tokens(e.name)]
        same = [e for e in hits if e.name.lower() == name.lower().strip()]
        return (same or hits)[0] if len(same or hits) == 1 else None

    def elsewhere(self) -> str:
        """The tabs not looked at in this request. A model busy with one page forgets that there are others."""
        left = [e for e in self.snap.elements if e.role == "tab" and e.name and e.state != "selected" and e.name not in self.tried and e.name.lower() != "new tab"][:8]
        return ". Other tabs, not looked at yet: " + ", ".join(f"{e.id} {e.name[:40]!r}" for e in left) if left else ""

    def _open(self, cmd: Cmd) -> str:
        browser = cmd.options[2] if len(cmd.options) == 3 else ""
        if cmd.n == 1:  # a search address built here from the user's own words, never by the model
            if self.ask_every:
                self.gate(safety.Verdict("confirm", f"Search {cmd.options[0]} for {cmd.options[1][:40]}?"))
            self.ui.status("acting", f"Searching {cmd.options[0]} for {cmd.options[1][:40]}")
            self.go(cmd.text, browser, search=True)
            return f"searched {cmd.options[0]} for {cmd.options[1]}"
        target = self.apps.resolve(cmd.text)
        # "prices note" names a window; "notes" alone is more likely the app than a page with that word in its title.
        there = self.window_like(cmd.text) if not target or target[0] == "app" and len(perceive.tokens(cmd.text)) > 1 else None
        if there and win32.focus(there):
            return f"switched to {win32.title(there)[:50]}"
        tab = None if target else self.tab_like(cmd.text)
        if tab and self.show_tab(self.snap.hwnd, tab):
            return f"{tab.name[:50]!r} is now the tab in front"
        if not target and perceive.in_the_way(self.snap):
            return self.uncover()
        unseen = [e for e in self.snap.elements if e.role == "tab" and e.name and e.state != "selected" and e.name not in self.tried and e.name.lower() != "new tab"]
        if not target and len(unseen) == 1 and self.snap.app in _BROWSERS and self.show_tab(self.snap.hwnd, unseen[0]):
            self.tried.add(unseen[0].name)
            return f"nothing is called {cmd.text[:40]!r}, so {unseen[0].name[:40]!r}, the one tab not looked at yet, is in front now. See whether it is that"
        if not target:
            raise Replan(f"no installed app or website called {cmd.text[:40]!r}{self.elsewhere()}")
        v = safety.check_open(target[0], target[1], self.said)
        self.gate(safety.Verdict("confirm", f"Open {target[1][:60]}?") if self.ask_every and v.level == "allow" else v)
        self.ui.status("acting", f"Opening {target[1][:50]}")
        if target[0] == "url":
            self.go(target[2], browser)
            return f"opened {target[1]}"
        ok, msg = self.apps.launch(target, self.cancel.is_set)
        self.check()
        if not ok:
            raise Replan(msg)
        return msg

    def go(self, url: str, browser: str = "", search: bool = False) -> None:
        """Open an address in the browser the user named, else the one in front, else one already open, else the default."""
        wanted = BROWSERS.get(browser)
        open_now = [h for h in [self.target(), *win32.list_windows()] if win32.exe_name(h) in ({wanted} if wanted else _BROWSERS)]
        if open_now and win32.focus(open_now[0]):
            already = None if re.search(r"\bnew\b", self.said, re.I) else self.tab_for(open_now[0], url)
            if already and self.show_tab(open_now[0], already) and not search:
                return
            self.browse(url, search)
            return
        ok, msg = self.apps.launch(("url", browser or "the browser", url), self.cancel.is_set, program=browser_program(wanted) if wanted else None)
        self.check()
        if not ok:
            raise Replan(msg)

    def tab_for(self, hwnd: int, url: str) -> Element | None:
        """A tab already showing this site, so that asking for it again does not open one more."""
        name = site_of(url) or next((n for n, host in HOSTS.items() if host in url), None)
        if not name or name in ("google", "maps", "twitter"):
            return None
        hits = [e for e in self.reader.read(hwnd).elements if e.role == "tab" and re.search(rf"\b{name}\b", e.name, re.I)]
        return next((e for e in hits if "selected" in e.state), hits[0] if hits else None)

    def show_tab(self, hwnd: int, tab: Element) -> bool:
        """Switch to a tab and make sure it is the one now showing."""
        name = lambda s: re.sub(r"\W+", " ", s.lower())[:24]
        self.moved, self.worked = True, hwnd
        self.reader.invoke(tab)
        end = time.perf_counter() + 1.5
        while time.perf_counter() < end:
            self.check()
            if name(tab.name).strip() in name(win32.title(hwnd) + " " * 24) or any(
                    e.role == "tab" and "selected" in e.state and e.name == tab.name for e in self.reader.read(hwnd).elements):
                return True
            time.sleep(0.04)
        return False

    def _closetab(self, cmd: Cmd) -> str:
        """Closes one tab by name, or every other one after asking. Never closes a tab it could not bring up first."""
        hwnd = self.snap.hwnd
        if cmd.text == "others":
            rest = [e for e in self.reader.read(hwnd).elements if e.role == "tab" and "selected" not in e.state]
            if not rest:
                return "there are no other tabs"
            self.gate(safety.Verdict("confirm", f"Close the {len(rest)} other tab{'s' * (len(rest) > 1)}?"))
        else:
            rest = [self.find(cmd)]
        for tab in rest:
            self.check()
            if not self.show_tab(hwnd, tab):
                raise Replan(f"could not switch to {tab.name[:40]!r}, so it was not closed")
            self.front()
            self.hands_off()
            old = win32.title(hwnd)
            win32.press("ctrl+w")
            end = time.perf_counter() + 1.5
            while win32.title(hwnd) == old and time.perf_counter() < end:
                self.check()
                time.sleep(0.03)
        return f"closed {len(rest)} tabs" if len(rest) > 1 else f"closed the tab {rest[0].name[:40]}"

    def same_thing(self, cmd: Cmd) -> bool:
        el = self.lookup(cmd.id)
        meant = perceive.tokens(self.judged[1])
        named = [e for e in self.snap.elements if e.role in ("link", "item") and e.name and perceive.tokens(e.name) <= meant]
        return bool(el and el.role in ("link", "item") and perceive.tokens(el.name) & meant and len(named) < 2)

    def search_field(self, snap: Snapshot | None = None) -> Element | None:
        """The page's or app's own search box: one that says so, else its only text field."""
        boxes = [e for e in (snap or self.snap).elements if e.role in ("edit", "combo") and e.enabled and not e.password and not perceive.ADDRESS.search(e.name)]
        named = [e for e in boxes if safety.SEARCHY.search(e.name) or re.search(r"looking for|what do you want", e.name, re.I)]
        edits = [e for e in boxes if e.role == "edit"]
        return named[0] if named else edits[0] if len(edits) == 1 and not edits[0].value else None

    def _find(self, cmd: Cmd) -> str:
        """Look for something the way a person does: on this screen, then with this page's own search, then in its text."""
        want = perceive.tokens(cmd.text) - perceive.COMMON
        if not self.search_field():  # writing in a document, looking things up in a browser: search where that is possible
            here = self.snap
            for v in self.views.values():
                self.snap = v
                if v.hwnd != here.hwnd and self.search_field():
                    self.front()
                    self.again.add(v.hwnd)
                    break
            else:
                self.snap = here
        for e in self.snap.elements:
            if want and e.role in ("link", "item", "tab", "button", "menuitem", "checkbox") and want <= perceive.tokens(e.name):
                return f"it is on this screen: {e.line()}"
        if perceive.in_the_way(self.snap):
            return self.uncover()
        box, key = self.search_field(), (self.snap.title.split(" - ")[-2:], sorted(want))
        if box and key not in self.searched:
            self.searched.append(key)
            self.ui.status("acting", f"Searching for {cmd.text[:50]}")
            self._type(Cmd("type", id=box.id, text=cmd.text))
            self._keys(Cmd("keys", text="enter"))
            return f"searched here for {cmd.text[:60]}"
        text = self.passages(cmd.text)
        self.seen += " " + text
        why = "already searched here for that" if box else "this screen has no search field"
        return f"{why}{self.untried()}" + (f". Text here: {text[:600]}" if text else "")

    def untried(self) -> str:
        """The ways on from this screen that have not been taken yet in this task, so that looking around gets somewhere."""
        left = [e for e in self.snap.elements if e.role in ("link", "item", "menuitem", "treeitem", "tab") and e.name and e.enabled
                and e.name not in self.tried and e.state != "selected" and not e.state.startswith("the page")][:12]
        if len(left) < 3:  # a page of buttons, such as an offer in front of everything else
            left += [e for e in self.snap.elements if e.role == "button" and e.name and e.enabled and e.name != "New Tab" and e.name not in self.tried and not safety.label_risk(e.name, self.snap)][:5]
        return ". Not opened yet: " + ", ".join(f"{e.id} {e.name[:36]!r}" for e in left) + ". Open the one most likely to lead there" if left else \
               ". Everything here has been opened already; go back, or say it could not be found"

    def _close(self, cmd: Cmd) -> str:
        el = self.find(cmd)
        if el.role != "tab":
            raise Replan(f"{el.id} is not a tab; use keys to close other things")
        if not re.search(r"\b(close|shut|band|remove|hata\w*|get rid)\b|बंद", self.said, re.I):
            self.gate(safety.Verdict("confirm", f"Close the tab {el.name[:40]}?"))
        self.acted = el
        return self._closetab(Cmd("closetab", id=el.id))

    def _pick(self, cmd: Cmd) -> str:
        """The result that fits, on a page whose links have this in their address: a video on YouTube.
        Results load one by one, so take the first of them unless another near the top names what was searched for."""
        end = time.perf_counter() + 7
        while time.perf_counter() < end:
            self.check()
            self.snap = self.views[self.snap.hwnd] = self.reader.read(self.target())
            near = [e for e in self.snap.elements if e.role == "link" and cmd.text in e.value and len(e.name) > 3 and site_of(e.value) == "youtube"][:6]
            want = perceive.tokens(cmd.options[0]) if cmd.options else set()
            if near:
                e = max(near, key=lambda e: len(want & perceive.tokens(e.name)))
                self.moved, self.worked = True, self.snap.hwnd
                self.ui.status("acting", f"Playing {e.name[:40]}", "Move the mouse to stop")
                if not self.reader.invoke(e):
                    self.front()
                    self._press(e)
                return f"playing {e.name[:60]}"
            time.sleep(0.15)
        raise Replan("the results did not show a video in time")

    def browse(self, url: str, search: bool = False) -> str:
        """A site asked for while a browser is in front opens there. A search on the site already showing reuses its tab."""
        h = self.target()
        shown = next((e.value for e in self.reader.read(h).elements if e.role == "edit" and re.search(r"address", e.name, re.I)), "")
        same = site_of(shown) if shown else None
        if not search and url in self.went and same and same == site_of(url):
            raise Replan(f"{site_of(url)} was already opened for this request and is in front. Do not open it again; if that was all, say done")
        self.went.add(url)
        old = win32.title(h)
        self.hands_off()
        self.check()
        self.moved, self.worked = True, h
        blank = old.lower().startswith(("new tab", "untitled"))
        reuse = blank or search and bool(same) and same == site_of(url)  # an empty tab is there to be used
        win32.press("ctrl+l" if reuse else "ctrl+t")
        end = time.perf_counter() + 2
        while time.perf_counter() < end:  # the new tab puts the cursor in its address bar
            self.check()
            f = self.reader.focused()
            if (reuse or win32.title(h) != old) and f and f.role == "edit" and safety.SEARCHY.search(f.name):
                break
            time.sleep(0.03)
        else:
            raise Replan("the browser did not give me its address bar")
        win32.type_text(url, self.cancel.is_set)
        self.check()
        tab = win32.title(h)
        win32.press("enter")
        end = time.perf_counter() + 6
        while win32.title(h) == tab and time.perf_counter() < end:
            self.check()
            time.sleep(0.03)
        return f"opened {url}"

    def _look(self, cmd: Cmd) -> str:
        self.ui.status("thinking", f"Looking for {cmd.text[:50]}")
        box = self.patiently(self.brain.locate, self.picture(self.snap), cmd.text)
        self.check()
        if not box:
            self.unseen += 1
            return f"could not see {cmd.text[:60]}"
        rect = self.eyes.to_screen(box, self.snap.rect)
        if not self.patiently(self.brain.confirm, self.eyes.for_model(self.eyes.grab(self.around(rect))), cmd.text):
            self.unseen += 1
            return f"could not see {cmd.text[:60]}"  # the model boxes something even when it is not there
        # Any words inside the spot are its real label, and the safety check needs to know them.
        l, t, r, b = self.snap.rect
        try:
            label = " ".join(x for x, _ in self.eyes.ocr_lines(self.eyes.grab((max(l, rect[0] - 24), max(t, rect[1] - 12), min(r, rect[2] + 24), min(b, rect[3] + 12)))))
        except Exception:
            label = "unreadable"  # not knowing is a reason to ask
        el = Element(self.reader.new_id(self.snap.hwnd, cmd.text), "seen", cmd.text[:60], rect, value=label[:80])
        self.snap.elements.append(el)
        return f"found it: {el.line()}"

    def around(self, rect) -> tuple[int, int, int, int]:
        l, t, r, b = self.snap.rect
        w, h = max(60, rect[2] - rect[0]), max(40, rect[3] - rect[1])
        return max(l, rect[0] - w), max(t, rect[1] - h), min(r, rect[2] + w), min(b, rect[3] + h)

    def _plan(self, cmd: Cmd) -> str:
        return ""

    def _read(self, cmd: Cmd) -> str:
        """Look through all the text of a page or document, not just what is in view."""
        text = self.passages(f"{cmd.text} {self.said}")
        if not text:
            text = "\n".join(e.name for e in self.snap.elements if e.role in ("text", "ocr", "link", "item") and e.name)[:1600]
        self.pictured, self.kind = text, "All the text there is"
        self.seen += " " + text
        return "read the page" if text else "there is no text here; use see"

    def _shot(self, cmd: Cmd) -> str:
        """Saved where Windows keeps its own screenshots."""
        whole = cmd.text == "screen"
        for h in win32.list_windows() if whole else [self.snap.hwnd]:
            if win32.exe_name(h) in safety.BLOCKED and not win32.user32.IsIconic(h):
                raise Replan("a private window is open, so I won't take a screenshot")
        if not whole and not win32.uncovered(self.snap.hwnd):
            raise Replan("another window is covering it, so bring it to the front with open first")
        if self.stale:  # a click just before this may still be loading its page
            self.refresh()
        img = self.eyes.grab(self.eyes.screen() if whole else self.snap.rect)
        path = self.eyes.save(img, "Screen" if whole else self.snap.title)
        return f"saved the screenshot as {path.name} in Pictures, Screenshots"

    def _see(self, cmd: Cmd) -> str:
        cmd = replace(cmd, text=cmd.text or self.said)
        self.ui.status("thinking", "Looking at the window")
        answer = self.patiently(self.brain.describe, self.picture(self.snap), cmd.text)
        self.check()
        self.pictured = " ".join(answer.split())[:400]
        self.seen += " " + self.pictured
        return "looked at the picture"

    def _ask(self, cmd: Cmd) -> str:
        got = self.ask_card("asking", cmd.text, cmd.options)
        self.check()
        if got is None:
            self.why = "No answer, so I stopped."
            raise Stop
        return f"the user answered: {got}"

    def settle(self, before: Snapshot, limit: float = 1.6) -> Snapshot:
        """Wait only until the screen stops changing, not for a fixed time.

        After something that loads a page or a dialog, one change is not the end of it (a browser first swaps
        Reload for Stop), so the screen must also hold still for a moment."""
        start = time.perf_counter()
        fg = self.target()
        # A button pressed in a window behind this one changes that window, not the one in front.
        hwnd = self.worked if self.worked and self.worked != fg and fg == self.fg_start and win32.user32.IsWindow(self.worked) else None
        hold = 0.22 if self.opened else 0.06
        last, since = None, start
        while True:
            self.check()
            now = self.reader.read(hwnd or self.target())
            t = time.perf_counter()
            if last is None or now.controls() != last.controls():
                since = t
            changed = now.hwnd != before.hwnd or now.controls() != before.controls()
            loading = any(e.role == "button" and re.match(r"stop( loading|$)", e.name, re.I) for e in now.elements[:60])
            if t - since >= hold and not loading and (changed or t - start > limit * 0.4):
                break
            if t - start > limit * (4 if loading else 1):
                break
            last = now
            time.sleep(0.03)
        now = self.enrich(now)
        # Keep anything vision already found while the same window is unchanged.
        if now.hwnd == before.hwnd and not self.stale and now.signature() == before.signature():
            now.elements += [e for e in before.elements if e.role == "seen"]
        return now
