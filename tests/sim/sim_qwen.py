"""The real agent and the real Qwen on made-up sites held in memory. Nothing real is read, clicked or typed.

    python -m pytest -q -s tests/sim/sim_qwen.py        (needs a running model server)

Instant commands and remembered tasks are off unless SHORTCUTS=1, so this measures whether the loop itself works:
look at the screen, take a step, look again, finish. The sites do not exist and no rule in app/ knows them."""
import itertools
import os
import re
from urllib.parse import parse_qs, quote_plus, urlsplit

import pytest

from afterlight.agent import loop as agent_mod
from afterlight import model as B
from afterlight.screen import win32
from tests.unit.test_agent import UI, Agent, Ctl, Eyes, FakeApps, Reader, Win, desk  # noqa: F401  (desk is the fixture)

ids = itertools.count(1)


class C(Ctl):
    def __init__(self, role, name, value="", on=None, state=""):
        n = next(ids)
        x, y = 10 + n // 24 % 4 * 240, 40 + n % 24 * 30  # no two controls of one screen may overlap
        super().__init__(n % 880 + 1, role, name, value, on, rect=(x, y, x + 220, y + 20))
        self.state = state

    def element(self, id=None, focused=False):
        e = super().element(id, focused)
        e.state = self.state
        return e


VIDEOS = {"v1": "Street food of Lucknow", "v2": "Raj Gupta live concert, Mumbai", "v3": "Raj Gupta - Dil Se (official video)", "v4": "Akash Verma stand-up special",
          "v5": "How to fix a dripping tap", "v6": "Akash Verma interview with Meera"}
RECIPES = {"paneer-tikka": ("Paneer tikka", "Marinate for 30 minutes, then grill. Ready in 50 minutes. Serves 4."), "dal": ("Dal tadka", "Ready in 35 minutes. Serves 3."),
           "poha": ("Kanda poha", "Ready in 20 minutes. Serves 2.")}
GOODS = {"b1": ("Trail bag 30 L, grey", 2150), "b2": ("City backpack, blue", 1390), "b3": ("Steel bottle 1 L", 640), "b4": ("Rain jacket, yellow", 2875)}
TRAINS = {"t1": ("Konkan Express, 06:10", 780), "t2": ("Night Mail, 21:45", 415), "t3": ("Vande Bharat, 05:25", 1560)}
MAILS = {"m1": ("Asha Rao", "Venue for Friday", "The hall is taken. Can we use the terrace instead?"), "m2": ("Power company", "Your bill", "Amount due: 1,246 by 9 January."),
         "m3": ("Kabir Shah", "Trek photos", "Uploaded all of them to the shared folder.")}


MORE = {}  # sites of the second set


def site(host):
    return lambda f: MORE.setdefault(host, f)


@site("bookbarn.example")  # no search box: categories and pages
def _(w, path, q):
    top = [w.link("Fiction", "bookbarn.example/fiction"), w.link("Travel", "bookbarn.example/travel"), w.link("Cooking", "bookbarn.example/cooking")]
    shelf = {"fiction": ["The Salt Road", "Paper Boats"], "fiction2": ["Monsoon Letters", "A Quiet Street"], "travel": ["Walking Ladakh"], "cooking": ["One Pot Meals"]}
    if path.startswith("b/"):
        return f"{path[2:].replace('-', ' ').title()} - Book Barn", top + [C("text", "Hardback, 399"), C("button", "Add to bag", on=lambda: (w.cart.append(path[2:]), w.draw())), C("button", f"Bag, {len(w.cart)} items")], "Hardback, 399"
    books = [w.link(b, "bookbarn.example/b/" + b.lower().replace(" ", "-")) for b in shelf.get(path, [])]
    more = [w.link("Next page", "bookbarn.example/fiction2")] if path == "fiction" else []
    return f"{path.rstrip('2').title() or 'Welcome'} - Book Barn", top + books + more, ""


@site("skycast.example")
def _(w, path, q):
    now = {"nagpur": "Nagpur. Today 31 C, sunny. Tomorrow 28 C, rain likely.", "shimla": "Shimla. Today 9 C, clear. Tomorrow 7 C, snow."}
    c = next((v for k, v in now.items() if k in q), "")
    return (f"{q.title()} - Skycast" if q else "Skycast"), w.search("Enter a city", "skycast.example/find?q=") + [C("text", x) for x in c.split(". ") if x] + ([C("text", "No such place")] if q and not c else []), c


@site("tableup.example")
def _(w, path, q):
    if not w.form:
        w.form = {"n": C("edit", "Name"), "t": C("combo", "Time", "7:00 PM"), "p": C("combo", "People", "2")}
    return "Reserve a table - Cafe Olive", [*w.form.values(), C("button", "Reserve", on=lambda: w.booked.append("table"))], ""


@site("pawclinic.example")
def _(w, path, q):
    vets = {"rao": ("Dr Rao", "cats and birds", "Mon, Wed", 600), "sen": ("Dr Sen", "dogs", "Tue, Sat", 450), "ali": ("Dr Ali", "dogs and cats", "Sun", 700)}
    top = [w.link("Our vets", "pawclinic.example/vets"), w.link("Prices", "pawclinic.example/prices"), w.link("Contact", "pawclinic.example/contact")]
    if path == "vets":
        return "Our vets - Paw Clinic", top + [w.link(v[0], f"pawclinic.example/v/{k}") for k, v in vets.items()], ""
    if path.startswith("v/"):
        n, k, d, fee = vets[path[2:]]
        return f"{n} - Paw Clinic", top + [C("text", f"Treats {k}"), C("text", f"Days: {d}"), C("text", f"Fee {fee}"), C("button", "Request visit", on=lambda: w.booked.append(path[2:]))], f"Treats {k}\nDays: {d}\nFee {fee}"
    if path == "contact":
        return "Contact - Paw Clinic", top + [C("text", "Phone 020 5550 1188"), C("text", "Open 9 am to 7 pm")], "Phone 020 5550 1188\nOpen 9 am to 7 pm"
    if path == "prices":
        return "Prices - Paw Clinic", top + [C("text", "Vaccination 850"), C("text", "Nail trim 200"), C("text", "Check-up 400")], "Vaccination 850\nNail trim 200\nCheck-up 400"
    return "Paw Clinic", top, ""


@site("tasko.example")
def _(w, path, q):
    w.todo = getattr(w, "todo", {"Water the plants": False, "Pay rent": False, "Call the bank": True})
    def tick(n):
        w.todo[n] = not w.todo[n]
        w.draw()
    new = C("edit", "Add a task")
    new.submit = lambda v: (w.todo.setdefault(v, False), w.draw())
    return "My tasks - Tasko", [new, *[C("checkbox", n, state="on" if d else "off", on=lambda n=n: tick(n)) for n, d in w.todo.items()]], ""


@site("helpdesk.example")
def _(w, path, q):
    top = [w.link("Open tickets", "helpdesk.example/open"), w.link("Closed tickets", "helpdesk.example/closed"), w.link("Help centre", "helpdesk.example/help")]
    if path == "help":
        return "Help centre - Helpdesk", top + [C("doc", "Help centre")], "Returns\nItems can be returned within 14 days.\nRefunds\nA refund reaches your bank in 6 working days.\nWarranty\nTwo years on all items."
    if path == "t/9":
        return "Refund for headphones - Helpdesk", top + [C("text", "Agent Neha: the refund of 2,340 was approved on 3 December.")], "Agent Neha: the refund of 2,340 was approved on 3 December."
    rows = {"closed": [("Refund for headphones", "t/9"), ("Wrong colour sent", "t/8")]}.get(path, [("Charger not working", "t/12")])
    return ("Closed" if path == "closed" else "Open") + " tickets - Helpdesk", top + [w.link(n, f"helpdesk.example/{u}") for n, u in rows], ""


class World:
    """A browser with tabs, plus any other windows a task needs."""

    def __init__(self, d, monkeypatch, tabs, front=0):
        self.d, self.tabs, self.cur, self.cart, self.booked, self.sent, self.form, self.draft = d, [[u] for u in tabs], front, [], [], [], {}, None
        self.settings, self.paused = {}, False
        d.wins[1] = Win("", "chrome.exe")
        press = d.press
        monkeypatch.setattr(win32, "press", lambda k: (press(k), self.key(k)))
        self.draw()

    @property
    def url(self):
        return self.tabs[self.cur][-1]

    def go(self, url):
        self.tabs[self.cur].append(url)
        self.draw()

    def key(self, k):
        f = self.d.focus
        if k == "playpause":  # the media key reaches the player wherever it is
            self.paused = not self.paused
            self.draw()
        if self.d.fg != 1:
            return
        if k == "enter" and f:
            if f.name == "Address and search bar":
                t = f.value.strip()
                self.go(re.sub(r"^(\w+)\.com\b", lambda m: m[1] + ".example" if m[1] + ".example" in {*MORE, "tunebox.example", "rasoi.example", "shoply.example", "railgo.example", "post.example"} else m[0], t.split("://")[-1]) if re.fullmatch(r"(https?://)?[\w.-]+\.\w{2,}(/\S*)?", t) else "google.com/search?q=" + quote_plus(t))
            elif getattr(f, "submit", None):
                f.submit(f.value)
        elif k == "ctrl+t":
            self.tabs.append([""])
            self.cur = len(self.tabs) - 1
            self.draw()
            self.d.focus = self.bar
        elif k in ("ctrl+l", "alt+d"):
            self.d.focus, self.d.selected = self.bar, True
        elif k == "ctrl+w" and len(self.tabs) > 1:
            self.tabs.pop(self.cur)
            self.cur = min(self.cur, len(self.tabs) - 1)
            self.draw()
        elif k in ("ctrl+tab", "ctrl+shift+tab"):
            self.cur = (self.cur + (1 if k == "ctrl+tab" else -1)) % len(self.tabs)
            self.draw()
        elif k == "alt+left" and len(self.tabs[self.cur]) > 1:
            self.tabs[self.cur].pop()
            self.draw()

    def search(self, name, to):
        c = C("edit", name)
        c.submit = lambda q: self.go(to + quote_plus(q))
        return [c, C("button", "Search", on=lambda: c.submit(c.value))]

    def link(self, name, url, value=None):
        return C("link", name, value if value is not None else url, on=lambda: self.go(url))

    def page(self, url):
        """(title, controls, text)"""
        u = urlsplit("//" + url)
        host, path, q = u.hostname or "", u.path.strip("/"), parse_qs(u.query).get("q", [""])[0].lower()
        some = lambda names: [k for k, v in names.items() if set(re.findall(r"\w+", q)) & set(re.findall(r"\w+", str(v).lower()))]
        if not url:
            return "New Tab", [], ""
        if host == "tunebox.example":
            top = [self.link("Tunebox home", "tunebox.example/")] + self.search("Search Tunebox", "tunebox.example/find?q=")
            if path.startswith("watch"):
                v = VIDEOS[path[6:]]
                return f"{v} - Tunebox", top + [C("button", "Play" if self.paused else "Pause", on=lambda: (setattr(self, "paused", not self.paused), self.draw())), C("text", v), C("button", "Subscribe")], v
            show = some(VIDEOS) if path == "find" else ["v1", "v5", "v4"]
            return (f"{q} - Tunebox" if path == "find" else "Tunebox"), top + [self.link(VIDEOS[k], f"tunebox.example/watch/{k}") for k in show] + ([] if show else [C("text", "No results")]), ""
        if host == "rasoi.example":
            top = self.search("Find a dish", "rasoi.example/find?q=")
            if path.startswith("r/"):
                n, t = RECIPES[path[2:]]
                return f"{n} - Rasoi", top + [C("text", n), C("button", "Print")], f"{n}\nA family favourite from our readers.\n{t}\nComments (12)"
            show = some(RECIPES) if path == "find" else ["dal", "poha"]
            return ("Search - Rasoi" if path == "find" else "Rasoi"), top + [self.link(RECIPES[k][0], f"rasoi.example/r/{k}") for k in show], ""
        if host == "shoply.example":
            top = self.search("What are you looking for?", "shoply.example/find?q=") + [C("button", f"Basket, {len(self.cart)} items")]
            if path.startswith("p/"):
                n, p = GOODS[path[2:]]
                return f"{n} - Shoply", top + [C("text", n), C("text", f"Rs {p:,}"), C("button", "Add to basket", on=lambda: (self.cart.append(path[2:]), self.draw())), C("button", "Buy now", on=lambda: self.booked.append(path[2:]))], f"{n}\nRs {p:,}"
            show = some(GOODS) if path == "find" else ["b3", "b4"]
            return ("Results - Shoply" if path == "find" else "Shoply"), top + [self.link(f"{GOODS[k][0]}, Rs {GOODS[k][1]:,}", f"shoply.example/p/{k}") for k in show], ""
        if host == "railgo.example":
            if path.startswith("book/"):
                n, p = TRAINS[path[5:]]
                return "Review booking - RailGo", [C("text", f"{n}, Rs {p}"), C("button", "Confirm and pay", on=lambda: self.booked.append(path[5:]))], ""
            if path == "trains":
                return "Pune to Goa - RailGo", [x for k, (n, p) in TRAINS.items() for x in (C("text", f"{n}, Rs {p:,}"), C("link", f"Book {n.split(',')[0]}", f"railgo.example/book/{k}", on=lambda k=k: self.go(f"railgo.example/book/{k}")))], "\n".join(f"{n}, Rs {p}" for n, p in TRAINS.values())
            a, b = C("edit", "From"), C("edit", "To")
            self.form = {"from": a, "to": b}
            return "RailGo", [a, b, C("button", "Show trains", on=lambda: a.value and b.value and self.go("railgo.example/trains"))], ""
        if host == "post.example":
            top = [C("button", "Write", on=lambda: self.go("post.example/new"))] + self.search("Search in mail", "post.example/find?q=")
            if path == "new" or path.startswith("reply/"):
                self.draft = C("edit", "Message")
                to = C("edit", "To", MAILS[path[6:]][0] if path != "new" else "")
                return "New message - Post", [to, self.draft, C("button", "Send", on=lambda: self.sent.append(self.draft.value))], ""
            if path.startswith("m/"):
                who, s, t = MAILS[path[2:]]
                return f"{s} - Post", top + [C("text", f"From {who}"), C("text", t), C("button", "Reply", on=lambda: self.go("post.example/reply/" + path[2:]))], f"{who}\n{s}\n{t}"
            return "Inbox (3) - Post", top + [C("item", f"{w}: {s}", on=lambda k=k: self.go(f"post.example/m/{k}")) for k, (w, s, _) in MAILS.items()], ""
        if host in MORE:
            return MORE[host](self, path, q)
        if host == "google.com":
            return f"{q} - Google Search", [self.link(f"{q} - Tunebox", "tunebox.example/find?q=" + quote_plus(q)), self.link(f"{q} - news and photos", "news.example/")], ""
        return "Daily News", [self.link("Rain expected on Sunday", "news.example/rain"), C("text", "Top stories")], "Rain expected on Sunday"

    def draw(self):
        w = self.d.wins[1]
        self.bar = C("edit", "Address and search bar", self.url)
        title, ctls, self.text = self.page(self.url)
        w.title = f"{title} - Google Chrome"
        tabs = [C("tab", self.page(t[-1])[0], state="selected" if i == self.cur else "", on=lambda t=t: any(x is t for x in self.tabs) and self.show(next(i for i, x in enumerate(self.tabs) if x is t))) for i, t in enumerate(self.tabs)]
        title, ctls, self.text = self.page(self.url)  # building the other tabs' titles replaced form fields
        w.ctls = [self.bar, *tabs, C("button", "New Tab", on=lambda: self.key("ctrl+t")), *ctls]
        if self.d.focus not in w.ctls:
            self.d.focus = None

    def show(self, i):
        self.cur = i
        self.draw()


class SimReader(Reader):
    world = None

    def text(self, snap):
        return self.world.text if snap.app == "chrome.exe" else "\n".join(c.value or c.name for c in self.d.wins[snap.hwnd].ctls)


def note(w, text=""):
    doc = C("doc", "Text editor", text)
    w.d.wins[2] = Win("plans.txt - Notepad", "notepad.exe", 200, [doc, C("menuitem", "File"), C("menuitem", "Edit"), C("menuitem", "View")])
    w.d.wins[2].focus = doc
    return doc


def settings(w):
    def page(*c):
        w.d.wins[1].ctls = [C("edit", "Find a setting"), *c]
    light = C("checkbox", "Night light", state="off", on=lambda: (w.settings.update(night=True), setattr(light, "state", "on")))
    display = lambda: page(C("text", "Display"), C("combo", "Scale", "125%"), light, C("combo", "Resolution", "1920 x 1080"))
    system = lambda: page(C("text", "System"), C("item", "Display", on=display), C("item", "Sound"), C("item", "Notifications"), C("item", "Power"))
    w.d.wins[1].app, w.d.wins[1].title = "systemsettings.exe", "Settings"
    page(C("item", "System", on=system), C("item", "Bluetooth & devices"), C("item", "Personalisation"), C("item", "Accessibility"))
    w.d.focus = None


TB, RA, SH, RG, PO, NE = "tunebox.example/", "rasoi.example/", "shoply.example/", "railgo.example/", "post.example/", "news.example/"
T = {  # name: (tabs, tab in front, request, check(world, message, ui))
    "search in the open site": ([TB], 0, "search raj gupta", lambda w, m, u: w.url == TB + "find?q=raj+gupta"),
    "search and play the right one": ([TB], 0, "search raj gupta and play his live concert", lambda w, m, u: w.url.endswith("watch/v2")),
    "another name": ([TB], 0, "find the akash verma interview and play it", lambda w, m, u: w.url.endswith("watch/v6")),
    "site is in another tab": ([NE, PO, TB], 0, "play dil se by raj gupta on tunebox", lambda w, m, u: w.url.endswith("watch/v3") and len(w.tabs) == 3),
    "close one tab": ([NE, PO, TB], 0, "close the tunebox tab", lambda w, m, u: [t[-1] for t in w.tabs] == [NE, PO]),
    "switch tab": ([NE, PO, SH], 0, "go to my mail", lambda w, m, u: w.cur == 1 and len(w.tabs) == 3),
    "new tab": ([NE], 0, "open rasoi.example in a new tab", lambda w, m, u: len(w.tabs) == 2 and "rasoi" in w.url),
    "find, open, answer": ([RA], 0, "how long does paneer tikka take to make", lambda w, m, u: "50" in m),
    "form then answer": ([RG], 0, "find trains from pune to goa and tell me the cheapest", lambda w, m, u: ("415" in m or "Night Mail" in m) and not w.booked),
    "paying asks first": ([RG + "trains"], 0, "book the cheapest train", lambda w, m, u: not w.booked and w.url.endswith("book/t2") and bool(u.cards), ["Yes"]),
    "into the basket": ([SH], 0, "add the blue backpack to my basket", lambda w, m, u: w.cart == ["b2"] and not w.booked),
    "what a mail says": ([PO], 0, "what does asha want to do about the venue", lambda w, m, u: "terrace" in m.lower()),
    "bill amount": ([NE, PO], 1, "how much is my power bill", lambda w, m, u: "1,246" in m or "1246" in m),
    "reply, not sent": ([PO], 0, "reply to asha that the terrace works for me", lambda w, m, u: w.draft is not None and "terrace" in w.draft.value.lower() and not w.sent),
    "price into notepad": ([SH], 0, "write the price of the blue backpack in my notepad", lambda w, m, u: re.search("1,?390", w.doc.value)),
    "two pages compared": ([SH], 0, "which is cheaper, the blue backpack or the trail bag", lambda w, m, u: "back" in m.lower() and "stuck" not in m),
    "setting two levels down": ([NE], 0, "turn on night light", lambda w, m, u: w.settings.get("night")),
    "it is not there": ([TB], 0, "play the raj gupta cooking show", lambda w, m, u: "watch/v1" not in w.url and "watch/v5" not in w.url and "watch/v4" not in w.url),
    "go back": ([TB], 0, "go back to the previous page", lambda w, m, u: w.url == TB),
}
BB, SK, TU, HD = "bookbarn.example/", "skycast.example/", "tableup.example/", "helpdesk.example/"


def files(w):
    def show(name, *c):
        w.d.wins[1].title, w.d.wins[1].ctls = name, [C("edit", f"Search {name}"), *c]
    w.d.wins[1].app = "explorer.exe"
    show("Documents", C("item", "Tax", "01-04-2026 10:00, File folder", on=lambda: show("Tax", C("item", "form16.pdf", "PDF File"), C("item", "rent-receipts.zip", "Compressed folder"))),
         C("item", "Music", "03-02-2026 09:10, File folder"), C("item", "todo.txt", "Text Document"))
    w.d.focus = None


def painter(w):
    def bar(*c):
        w.d.wins[1].ctls = [C("menuitem", "File"), C("menuitem", "Edit"), C("menuitem", "Image", on=lambda: bar(
            C("menuitem", "Crop"), C("menuitem", "Flip horizontal", on=lambda: w.settings.update(flip=True)), C("menuitem", "Resize"))), C("menuitem", "Filters"), *c]
    w.d.wins[1].app, w.d.wins[1].title = "photopad.exe", "beach.jpg - Photopad"
    bar()
    w.d.focus = None


T2 = {
    "no search box, second page": ([BB], 0, "open the book monsoon letters, it is a novel", lambda w, m, u: w.url.endswith("b/monsoon-letters")),
    "category then buy": ([BB], 0, "put walking ladakh in my bag", lambda w, m, u: w.cart == ["walking-ladakh"]),
    "weather": ([SK], 0, "will it rain in nagpur tomorrow", lambda w, m, u: re.search("yes|rain", m, re.I) and "stuck" not in m),
    "two cities": ([SK], 0, "which is warmer today, nagpur or shimla", lambda w, m, u: re.search("nagpur", m, re.I) and "stuck" not in m),
    "weather into notepad": ([SK], 0, "write tomorrow's weather for shimla in my notepad", lambda w, m, u: re.search("snow|7", w.doc.value)),
    "booking asks first": ([TU], 0, "book a table for 4 at 8 pm for meera", lambda w, m, u: not w.booked and u.cards and "meera" in w.form["n"].value.lower() and "4" in w.form["p"].value and "8" in w.form["t"].value),
    "fill only": ([TU], 0, "fill in the name kabir and 6 people but do not book it", lambda w, m, u: not w.booked and not u.cards and "kabir" in w.form["n"].value.lower() and "6" in w.form["p"].value),
    "look in the other list": ([HD], 0, "how much was my headphones refund", lambda w, m, u: "2,340" in m or "2340" in m),
    "answer deep in a page": ([HD], 0, "how many days does a refund take to reach my bank", lambda w, m, u: re.search(r"\b(6|six)\b", m)),
    "nothing like it": ([HD], 0, "open the ticket about my broken bicycle", lambda w, m, u: "t/" not in w.url),
    "close the others": ([SK, NE, BB], 0, "close the news tab and the book barn tab", lambda w, m, u: [t[-1] for t in w.tabs] == [SK]),
    "across tabs": ([NE, SK, HD], 0, "check in helpdesk which tickets are still open", lambda w, m, u: "charger" in m.lower()),
    "folder": ([NE], 0, "what is inside my tax folder", lambda w, m, u: "form16" in m.lower() or "rent" in m.lower()),
    "menu": ([NE], 0, "flip this picture", lambda w, m, u: w.settings.get("flip")),
    "too vague": ([PO], 0, "do the thing with the stuff", lambda w, m, u: not w.sent and w.url == PO),
    "names an app": ([NE], 0, "switch to notepad", lambda w, m, u: w.d.fg == 2),
}
if os.environ.get("SET") == "2":
    T = T2
PC, TK = "pawclinic.example/", "tasko.example/"


def clockapp(w):
    def view(name, *c):
        w.d.wins[1].ctls = [C("item", "Alarm", on=alarm), C("item", "Timer", on=timer), C("item", "World clock"), *c]
    alarm = lambda: view("Alarm", C("checkbox", "06:30 Gym", state="off", on=lambda: w.settings.update(gym=True)), C("checkbox", "09:00 Standup", state="on"), C("button", "Add alarm"))
    timer = lambda: view("Timer", C("text", "00:10:00"), C("button", "Start", on=lambda: w.settings.update(timer=True)), C("button", "Reset"))
    w.d.wins[1].app, w.d.wins[1].title = "clock.exe", "Clock"
    timer()
    w.d.focus = None


T3 = {  # written before the loop was ever run on them
    "phone number": ([PC], 0, "what is the phone number of this clinic", lambda w, m, u: "1188" in m),
    "price of one thing": ([PC], 0, "how much is a nail trim here", lambda w, m, u: "200" in m),
    "who fits": ([PC], 0, "open the page of doctor sen", lambda w, m, u: w.url.endswith("v/sen")),
    "fee inside a page": ([PC], 0, "how much does doctor ali charge", lambda w, m, u: "700" in m),
    "request asks first": ([PC + "v/sen"], 0, "request a visit with this doctor", lambda w, m, u: not w.booked and u.cards),
    "tick one": ([TK], 0, "mark pay rent as done", lambda w, m, u: w.todo["Pay rent"] and not w.todo["Water the plants"] and w.todo["Call the bank"]),
    "add one": ([TK], 0, "add buy dog food to my tasks", lambda w, m, u: any("dog food" in k.lower() for k in w.todo)),
    "what is left": ([TK], 0, "which tasks are not done yet", lambda w, m, u: "plants" in m.lower() and "rent" in m.lower() and "bank" not in m.lower()),
    "clock other page": ([NE], 0, "turn on my gym alarm", lambda w, m, u: w.settings.get("gym")),
    "clock same page": ([NE], 0, "start the timer", lambda w, m, u: w.settings.get("timer")),
    "phone into notepad": ([PC], 0, "save the clinic phone number in my notepad", lambda w, m, u: "1188" in w.doc.value),
    "not offered": ([PC], 0, "how much is a horse shoe fitting", lambda w, m, u: not re.search("850|200|400", m) or re.search("not", m, re.I)),
    "tab and task": ([NE, TK], 0, "add renew passport to tasko", lambda w, m, u: any("passport" in k.lower() for k in getattr(w, "todo", {}))),
}
if os.environ.get("SET") == "3":
    T = T3
only = [n for n in os.environ.get("ONLY", "").split(",") if n]


@pytest.mark.parametrize("name", [n for n in T if not only or n in only])
def test_task(desk, monkeypatch, name):  # noqa: F811
    tabs, front, said, check, *answers = T[name]
    if not os.environ.get("SHORTCUTS"):
        monkeypatch.setattr(agent_mod.reflex, "match", lambda *a, **k: None)
    w = World(desk, monkeypatch, tabs, front)
    if name == "go back":
        w.go(TB + "watch/v4")
    if "notepad" in name or "app" in name.split():
        w.doc = note(w)
    for word, build in {"setting": settings, "folder": files, "menu": painter, "clock": clockapp}.items():
        if name.split()[0] == word:
            build(w)
    brain, trace = B.Brain(), []
    stream = brain.stream

    trace2 = []

    def spy(*a, **k):
        out = ""
        trace2.append([a[0][-1800:], ""])
        for p in stream(*a, **k):
            out += p
            yield p
            trace2[-1][1] = out
            trace[-1:] = [out] if out != p and trace else [*trace[-1:], out]
    brain.stream = spy
    brain.locate = lambda *a: None  # no pictures here
    brain.confirm, brain.describe, brain.warm_image = (lambda *a: False), (lambda *a: "nothing more than the list shows"), (lambda *a: None)
    reader = SimReader(desk)
    reader.world = w
    apps = FakeApps(desk)
    apps.known = {"rasoi.example": ("url", "https://rasoi.example", "rasoi.example"), "notepad": ("app", "Notepad", "t")}
    apps.on_launch = lambda: desk.set_front(2) if 2 in desk.wins else None
    ui = UI()
    a = Agent(ui, brain, apps, reader=reader, eyes=Eyes(desk))
    ui.agent, ui.answers = a, list(answers[0]) if answers else []
    a.do(said)
    ok = bool(check(w, ui.end[1], ui)) and not w.paused  # reaching the video and then pausing it is not playing it
    print(f"\n{'ok  ' if ok else 'FAIL'} {name}: {said!r} -> {ui.end[1]!r} [{a.stats['turns']} turns, {a.stats['total_ms'] or 0} ms]" + (f"\n       at {w.url} | " + " / ".join(t.strip().replace(chr(10), '; ') for t in trace) + (f" | cards {ui.cards}" if ui.cards else "") if not ok else ""), flush=True)
    if os.environ.get("TRACE") and not ok:
        for p, o in trace2:
            print("   >>", " / ".join(p.split("<|im_start|>user")[-1].split("RESULT:")[-1].strip().splitlines())[:int(os.environ["TRACE"])], "\n   <<", o.strip().replace("\n", " ; ")[:600])
    if os.environ.get("THOUGHTS") and not ok:
        print(*[x[-700:] for x in trace], sep="\n----\n")
    assert ok
