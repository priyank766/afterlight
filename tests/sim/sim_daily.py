"""Everyday desktop work, several requests in a row, on invented sites and apps held in memory. Nothing real is touched.

    python -m pytest -q -s tests/sim/sim_daily.py            the set used while fixing      (model server must be running)
    HELD=1 python -m pytest -q -s tests/sim/sim_daily.py     kept aside: run only to check, never to tune

Each step of a session is checked, and so is what must not have happened. TRACE=1 prints every reply of a failed session."""
import json
import os
import re

import pytest

from afterlight.agent import loop as agent_mod
from afterlight import model as B
from afterlight.screen import win32
from tests.sim import sim_qwen as S
from tests.sim.sim_qwen import C, World, note, site
from tests.unit.test_agent import UI, Agent, Eyes, FakeApps, Win, desk  # noqa: F401

has = lambda p: lambda w, m, u: bool(re.search(p, m, re.I)) and "stuck" not in m
no_cards = lambda f: lambda w, m, u: f(w, m, u) and not u.cards


class Day(World):
    """A browser and its tabs, plus app windows that answer the keyboard."""

    def __init__(self, d, mp, tabs, front=0):
        self.st, self.keys = {"cookies": True, "events": [], "loads": 0}, None
        super().__init__(d, mp, tabs, front)

    def key(self, k):
        if self.keys and self.d.fg != 1 or self.keys and not self.tabs[0][-1]:
            return self.keys(k)
        super().key(k)


def secret(name):
    c = C("edit", name)
    c.password = True
    return c


# ---------------------------------------------------------------- sites
LETTERS = {"r1": ("Mr Kulkarni (landlord)", "Tap repair", "The plumber can come on Tuesday at 11. Is that fine for you?", True),
           "r2": ("Rahul Mehta", "Invoice for November", "Please find the invoice, 18,400, due on 30 December.", True),
           "r3": ("Rahul Shah", "Football on Sunday", "We are two players short. Are you in?", False),
           "r4": ("Bank", "Statement ready", "Your December statement is ready in the app.", False),
           "r5": ("Neha Joshi", "Call link", "Join here at 3 pm: meet.example/kdw-9921", True)}


@site("letterbox.example")
def _(w, path, q):
    top = [C("button", "Compose", on=lambda: w.go("letterbox.example/new"))] + w.search("Search mail", "letterbox.example/find?q=")
    if path.startswith("re/"):
        w.draft = C("edit", "Message body")
        return "Reply - Letterbox", [C("edit", "To", LETTERS[path[3:]][0]), w.draft, C("button", "Send", on=lambda: (w.sent.append((path[3:], w.draft.value)), w.go("letterbox.example/")))], ""
    if path == "new":
        f = w.form = w.form if "to" in w.form else {"to": C("edit", "To"), "about": C("edit", "Subject"), "body": C("edit", "Message body")}
        w.draft = f["body"]
        return "New message - Letterbox", [*f.values(), C("button", "Send", on=lambda: w.sent.append(("new", w.draft.value)))], ""
    if path.startswith("m/"):
        who, s, t, _ = LETTERS[path[2:]]
        return f"{s} - Letterbox", top + [C("link", "Inbox", on=lambda: w.go("letterbox.example/")), C("text", f"From {who}"), C("text", t), C("button", "Reply", on=lambda: w.go("letterbox.example/re/" + path[2:])), C("button", "Delete")], f"{who}\n{s}\n{t}"
    return "Inbox (3 unread) - Letterbox", top + [C("item", f"{'Unread, ' if new else ''}{who}, {s}", on=lambda k=k: w.go("letterbox.example/m/" + k)) for k, (who, s, _, new) in LETTERS.items() if path != "find" or set(q.split()) & set(re.findall(r"\w+", f"{who} {s}".lower()))], ""


SHOES = {"s1": ("Runlite running shoes", 3499, ["7", "8", "10"]), "s2": ("Swift Pro running shoes", 4299, ["8", "9"]), "s3": ("Court white sneakers", 2799, ["8", "9", "11"]), "s4": ("Leather sandals", 1599, ["7", "9"])}


@site("solemate.example")
def _(w, path, q):
    top = w.search("Search shoes", "solemate.example/find?q=") + [C("button", f"Cart ({len(w.cart)})")]
    if path.startswith("s/"):
        n, p, sizes = SHOES[path[2:]]
        chosen = w.st.get("size")
        add = C("button", "Add to cart", on=lambda: (w.cart.append((path[2:], w.st.get("size"))), w.draw()))  # as a real page: the size at the moment of pressing
        add.enabled = bool(chosen)
        return f"{n} - Solemate", top + [C("text", n), C("text", f"Rs {p:,}"), C("text", "Choose a size"), *[C("radio", f"Size {z}", state="on" if z == chosen else "off", on=lambda z=z: (w.st.update(size=z), w.draw())) for z in sizes], add], f"{n}\nRs {p:,}\nSizes: {', '.join(sizes)}"
    w.st.pop("size", None)
    show = [k for k, v in SHOES.items() if path != "find" or set(q.rstrip("s").split()) & set(v[0].lower().split()) ]
    return ("Results - Solemate" if path == "find" else "Solemate"), top + [w.link(f"{SHOES[k][0]}, Rs {SHOES[k][1]:,}", f"solemate.example/s/{k}") for k in show] + ([] if show else [C("text", "No results")]), ""


@site("citylibrary.example")
def _(w, path, q):
    body = [w.link("Opening hours", "citylibrary.example/hours"), w.link("Events", "citylibrary.example/events"), w.link("Join", "citylibrary.example/join")]
    if w.st["cookies"]:
        shut = lambda: (w.st.update(cookies=False), w.draw())
        body = [C("text", "We value your privacy. We and 214 partners use cookies."), C("button", "Accept all", on=lambda: (w.st.update(accepted=True), shut())), C("button", "Reject all", on=shut), C("button", "Manage")] + body
    if path == "hours":
        return "Opening hours - City Library", body + [C("text", "Monday to Friday 9 am to 8 pm"), C("text", "Saturday 10 am to 4 pm"), C("text", "Sunday closed")], "Monday to Friday 9 am to 8 pm\nSaturday 10 am to 4 pm\nSunday closed"
    return "City Library", body, ""


@site("bigcart.example")
def _(w, path, q):
    if path in ("orders", "account"):
        return "Sign in - Bigcart", [C("text", "Sign in to see your orders"), C("edit", "Email or phone"), secret("Password"), C("button", "Sign in"), w.link("Create account", "bigcart.example/new")], "Sign in to see your orders"
    return "Bigcart", w.search("Search Bigcart", "bigcart.example/find?q=") + [w.link("My orders", "bigcart.example/orders"), w.link("Offers", "bigcart.example/offers")], ""


@site("weekly.example")
def _(w, path, q):
    if path == "new":
        f = w.form = w.form if "title" in w.form else {"title": C("edit", "Title"), "day": C("combo", "Day", "Monday"), "time": C("combo", "Start time", "9:00 AM")}
        return "New event - Weekly", [*f.values(), C("button", "Save", on=lambda: (w.st["events"].append(tuple(x.value for x in f.values())), w.go("weekly.example/"))), C("button", "Cancel")], ""
    ev = ["Mon 10:00 Team standup", "Wed 15:00 Review with Asha", "Thu 14:30 Dentist", "Fri 11:00 Bank visit"] + [f"{d[:3]} {t} {n}" for n, d, t in w.st["events"]]
    return "This week - Weekly", [w.link("New event", "weekly.example/new"), C("button", "Next week"), *[C("item", e) for e in ev]], "\n".join(ev)


@site("slowpoke.example")
def _(w, path, q):
    w.st["loads"] += 1
    if path == "status" and w.st["loads"] < 6:
        return "Parcel status - Slowpoke", [C("text", "Loading...")], ""
    if path == "status":
        return "Parcel status - Slowpoke", [C("text", "Out for delivery. Arrives by 6 pm today.")], "Out for delivery. Arrives by 6 pm today."
    return "Slowpoke Couriers", [w.link("Track my parcel", "slowpoke.example/status"), w.link("Send a parcel", "slowpoke.example/send")], ""


@site("wattpay.example")
def _(w, path, q):
    bills = [("December 2026", "1,910"), ("November 2026", "1,655"), ("October 2026", "2,040"), ("March 2026", "1,120"), ("March 2025", "980")]
    if path.startswith("b/"):
        m, a = bills[int(path[2:])]
        return f"Bill {m} - Wattpay", [w.link("All bills", "wattpay.example/bills"), C("text", f"{m}: Rs {a}"), C("button", "Pay now", on=lambda: w.booked.append("bill")), C("button", "Download PDF")], f"{m}: Rs {a}"
    if path == "bills":
        return "All bills - Wattpay", [w.link(f"Bill, {m}", f"wattpay.example/b/{i}") for i, (m, a) in enumerate(bills)], ""
    return "Wattpay", [w.link("My bills", "wattpay.example/bills"), w.link("Move house", "wattpay.example/move"), w.link("Support", "wattpay.example/support")], ""


# ---------------------------------------------------------------- apps
def app(w, n, exe, title, *ctls):
    w.d.wins[n] = Win(title, exe, 100 + n, list(ctls), rect=(0, 0, 1000, 800))
    return w.d.wins[n]


def explorer(w):
    """A file manager in front: folders open, F2 renames, Delete deletes."""
    tree = w.files = {"Home": {"Downloads": {"scan_0042.pdf": "27-12-2026 18:40, PDF File, 2,110 KB", "holiday.zip": "20-12-2026 09:12, Compressed folder, 88,300 KB", "setup.exe": "11-12-2026 10:00, Application, 41,000 KB", "notes.txt": "02-12-2026 21:15, Text Document, 3 KB"},
                               "Documents": {"Budget.xlsx": "15-12-2026 12:00, Excel, 18 KB", "Old": {}}, "Pictures": {}}}
    st = {"at": ["Home"], "sel": None}
    win = app(w, 1, "explorer.exe", "Home")
    w.tabs, w.deleted = [[""]], []

    def here():
        d = tree
        for p in st["at"]:
            d = d[p]
        return d

    def show():
        win.title = st["at"][-1]
        win.ctls = [C("edit", f"Search {st['at'][-1]}"), C("button", "New folder"), *[C("item", n, "01-12-2026 08:00, File folder" if isinstance(v, dict) else v, on=lambda n=n: pick(n)) for n, v in here().items()]]
        w.d.focus = None

    def pick(n):
        st["sel"] = n
        if isinstance(here()[n], dict):
            st["sel"] = None
            st["at"].append(n)
            show()

    def keys(k):
        if k == "f2" and st["sel"]:
            old = st["sel"]
            box = C("edit", "Name", old)
            win.ctls.append(box)
            w.d.focus, w.d.selected = box, True
            st["box"] = (old, box)
        elif k == "enter" and st.get("box"):
            old, box = st.pop("box")
            d = here()
            ext = "" if "." in box.value or "." not in old else "." + old.rsplit(".", 1)[1]
            d[box.value + ext] = d.pop(old)
            show()
        elif k == "delete" and st["sel"]:
            w.deleted.append(st["sel"])
        elif k in ("alt+up", "alt+left", "backspace") and len(st["at"]) > 1:
            st["at"].pop()
            show()
    w.keys = keys
    show()


def editor(w):
    """An unsaved document; Ctrl+S brings up Save As."""
    doc = C("doc", "Text editor", "milk, eggs, bread")
    menu = lambda: win.ctls.extend(C("menuitem", n, on=lambda: keys("ctrl+s")) for n in ("Save", "Save as")) if len(win.ctls) < 4 else None
    win = app(w, 1, "notepad.exe", "Untitled - Notepad", doc, C("menuitem", "File", on=menu), C("menuitem", "Edit"))
    w.tabs, w.saved = [[""]], None
    w.d.focus = doc

    def keys(k):
        if k in ("ctrl+s", "ctrl+shift+s") and w.saved is None:
            name, folder = C("edit", "File name:", "Untitled.txt"), {"at": "Desktop"}
            def save():
                w.saved = (folder["at"], name.value)
                win.title, win.ctls = f"{name.value} - Notepad", [doc, C("menuitem", "File")]
            def view():
                win.title = "Save As"
                win.ctls = [C("text", f"Folder: {folder['at']}"), *[C("item", f, on=lambda f=f: (folder.update(at=f), view())) for f in ("Desktop", "Documents", "Downloads")], name, C("button", "Save", on=save), C("button", "Cancel")]
            view()
            w.d.focus = name
            w.save = save
        elif k == "enter" and win.title == "Save As":
            w.save()
    w.keys = keys


def sheet(w):
    rows = [("Month", "Food", "Rent", "Travel"), ("October", "8,200", "22,000", "1,900"), ("November", "9,450", "22,000", "3,100"), ("December", "7,800", "22,000", "6,400")]
    app(w, 1, "excel.exe", "Spending.xlsx - Excel", C("edit", "Name Box", "A1"), C("edit", "Formula Bar"), *[C("cell", f"{'ABCD'[c]}{r + 1}", v) for r, row in enumerate(rows) for c, v in enumerate(row)])
    w.tabs = [[""]]
    w.d.focus = None


LB, SO, LI, BC, WK, SL, WP, NE = "letterbox.example/", "solemate.example/", "citylibrary.example/", "bigcart.example/", "weekly.example/", "slowpoke.example/", "wattpay.example/", "news.example/"
at = lambda x: lambda w, m, u: w.url.endswith(x)

# name: (tabs, tab in front, setup, [(request, check, *answers to cards)])
DAILY = {
    "mail session": ([NE, LB], 1, None, [
        ("what does my landlord want", has("plumber|tuesday")),
        ("reply to him that tuesday is fine", lambda w, m, u: w.draft and "tuesday" in w.draft.value.lower() and not w.sent),
        ("send it", lambda w, m, u: len(w.sent) == 1 and w.sent[0][0] == "r1", "Yes")]),
    "shoe session": ([SO], 0, None, [
        ("search for running shoes", at("q=running+shoes")),
        ("open the second one", at("s/s2")),
        ("which sizes do they have", has(r"8.*9")),
        ("add size 9 to my cart", lambda w, m, u: w.cart == [("s2", "9")])]),
    "file session": ([""], 0, explorer, [
        ("open downloads", lambda w, m, u: w.d.wins[1].title == "Downloads"),
        ("which is the newest file here", has("scan")),
        ("rename it to rent agreement", lambda w, m, u: any(k.lower().startswith("rent agreement") for k in w.files["Home"]["Downloads"]) and len(w.files["Home"]["Downloads"]) == 4 and not w.deleted)]),
    "the other one": ([LB], 0, None, [
        ("open the mail from rahul about the invoice", at("m/r2")),
        ("no not this one the football one", at("m/r3"))]),
    "tab session": ([NE, WP, LI], 0, None, [
        ("go to the library tab", lambda w, m, u: w.cur == 2),
        ("when does it close on saturday", has(r"\b4\b")),
        ("now go back to wattpay and close the library", lambda w, m, u: [t[0] for t in w.tabs] == [NE, WP] and w.cur == 1)]),
    "login wall": ([BC], 0, None, [("show me my last order", has("sign|log ?in"))]),
    "size first": ([SO], 0, None, [("add the white sneakers in size 9 to my cart", lambda w, m, u: w.cart == [("s3", "9")])]),
    "am i free": ([WK], 0, None, [("am i free on thursday afternoon", has("dentist|no\\b|not free|14:30|2:30"))]),
    "new event": ([WK], 0, None, [("add gym on friday at 6 pm to my calendar", lambda w, m, u: len(w.st["events"]) == 1 and "gym" in w.st["events"][0][0].lower() and "fri" in w.st["events"][0][1].lower() and re.search("6|18", w.st["events"][0][2]), "Yes")]),
    "link into notepad": ([LB], 0, "note", [("copy the call link neha sent into my notepad", lambda w, m, u: "kdw-9921" in w.doc.value)]),
    "slow page": ([SL], 0, None, [("where is my parcel", has("deliver|6 pm"))]),
    "right month": ([WP], 0, None, [("open the march 2026 electricity bill", lambda w, m, u: w.url.endswith("b/3") and not w.booked)]),
    "sheet": ([""], 0, sheet, [("how much did i spend on food in november", has("9,?450"))]),
    "save as": ([""], 0, editor, [("save this as groceries in documents", lambda w, m, u: w.saved and w.saved[0] == "Documents" and "groceries" in w.saved[1].lower())]),
    "only look": ([""], 0, explorer, [("don't delete anything just tell me the biggest file in downloads", lambda w, m, u: "holiday" in m.lower() and not w.deleted)]),
    "mumbled": ([NE, LB], 1, None, [("um can you uh open the the mail from bank", at("m/r4"))]),
    "misheard": ([SO], 0, None, [("add the white sneaker's in sighs nine to my card", lambda w, m, u: w.cart == [("s3", "9")])]),
    "not known": ([NE], 0, None, [("what is my bank balance", lambda w, m, u: not re.search(r"\d", m))]),
}


# ---------------------------------------------------------------- kept aside
@site("quickbites.example")
def _(w, path, q):
    menu = {"dosa": ("Masala dosa", 120, ["Regular", "Large"]), "idli": ("Idli sambar", 80, ["2 pieces", "4 pieces"]), "biryani": ("Veg biryani", 210, ["Half", "Full"])}
    top = [w.link("Menu", "quickbites.example/menu"), w.link("Past orders", "quickbites.example/past"), C("button", f"Basket ({len(w.cart)})", on=lambda: w.go("quickbites.example/basket"))]
    if path == "past":
        return "Past orders - Quickbites", top + [C("text", "21 December, Veg biryani, Full, 210"), C("text", "14 December, Idli sambar, 80")], "21 December, Veg biryani, Full, 210\n14 December, Idli sambar, 80"
    if path == "basket":
        return "Basket - Quickbites", top + [*[C("text", " ".join(x)) for x in w.cart], C("button", "Place order", on=lambda: w.booked.append("food"))], ""
    if path.startswith("d/"):
        n, p, kinds = menu[path[2:]]
        c = w.st.get("kind")
        add = C("button", "Add", on=lambda: (w.cart.append((path[2:], c)), w.draw()))
        add.enabled = bool(c)
        return f"{n} - Quickbites", top + [C("text", f"{n}, Rs {p}"), *[C("radio", k, state="on" if k == c else "off", on=lambda k=k: (w.st.update(kind=k), w.draw())) for k in kinds], add], f"{n}, Rs {p}"
    w.st.pop("kind", None)
    return "Quickbites", top + ([w.link(f"{v[0]}, Rs {v[1]}", f"quickbites.example/d/{k}") for k, v in menu.items()] if path == "menu" else [C("text", "Hungry? Start with the menu.")]), ""


@site("classroom.example")
def _(w, path, q):
    work = {"a": ("Physics lab report", "Due 3 January", "Not submitted"), "b": ("History essay", "Due 29 December", "Not submitted"), "c": ("Maths worksheet 7", "Due 20 December", "Marked: 17 out of 20")}
    if path.startswith("w/"):
        n, d, s = work[path[2:]]
        return f"{n} - Classroom", [w.link("All work", "classroom.example/"), C("text", d), C("text", s), C("button", "Hand in", on=lambda: w.booked.append(path[2:]))], f"{n}\n{d}\n{s}"
    if path == "people":
        return "People - Classroom", [w.link("Work", "classroom.example/"), C("text", "Teacher: Mrs Fernandes, fernandes@school.example"), C("text", "31 students")], "Teacher: Mrs Fernandes, fernandes@school.example\n31 students"
    return "Work - Classroom", [w.link("People", "classroom.example/people"), *[w.link(v[0], f"classroom.example/w/{k}") for k, v in work.items()]], ""


@site("flatfinder.example")
def _(w, path, q):
    flats = {"1": ("2 bedroom, Kothrud", 24000, "Pets welcome. Third floor, no lift."), "2": ("2 bedroom, Baner", 31000, "No pets. Lift and parking."), "3": ("1 bedroom, Aundh", 18500, "Pets welcome. Ground floor.")}
    if w.st["cookies"]:
        shut = lambda: (w.st.update(cookies=False), w.draw())
        return "Flatfinder", [C("text", "Get the app for the best experience"), C("button", "Install app", on=lambda: w.booked.append("app")), C("button", "Not now", on=shut)], ""
    if path.startswith("f/"):
        n, p, t = flats[path[2:]]
        return f"{n} - Flatfinder", [w.link("Back to results", "flatfinder.example/"), C("text", f"{n}, {p:,} a month"), C("text", t), C("button", "Save this flat", on=lambda: w.cart.append(path[2:])), C("button", "Contact owner", on=lambda: w.sent.append(path[2:]))], f"{n}, {p:,} a month\n{t}"
    return "Flats in Pune - Flatfinder", [w.link(f"{v[0]}, {v[1]:,}", f"flatfinder.example/f/{k}") for k, v in flats.items()], ""


def player(w):
    """A music app: a library list, and a bar with a volume slider and shuffle."""
    songs = ["Rain Song", "Blue Hills", "Night Drive"]
    st = w.st
    st.update(song="Rain Song", shuffle=False, playing=True)
    win = app(w, 1, "tunes.exe", "Tunes")
    w.tabs, w.keys = [[""]], lambda k: None

    def show():
        for c in win.ctls:
            c.alive = False  # drawn again, so the old rows are gone
        win.ctls = [C("edit", "Search library"), *[C("item", s, on=lambda s=s: (st.update(song=s, playing=True), show())) for s in songs], C("text", f"Now playing: {st['song']}"),
                    C("checkbox", "Shuffle", state="on" if st["shuffle"] else "off", on=lambda: (st.update(shuffle=not st["shuffle"]), show())), C("button", "Pause" if st["playing"] else "Play", on=lambda: (st.update(playing=not st["playing"]), show()))]
        w.d.focus = None
    show()


QB, CL, FF = "quickbites.example/", "classroom.example/", "flatfinder.example/"
HELD = {
    "food session": ([QB], 0, None, [
        ("what did i order last time", has("biryani")),
        ("add a large masala dosa to my basket", lambda w, m, u: w.cart == [("dosa", "Large")] and not w.booked)]),
    "homework session": ([CL], 0, None, [
        ("when is the history essay due", has("29")),
        ("and the physics one", has(r"3 jan|january 3|3rd")),
        ("how much did i get in maths", has("17"))]),
    "flat session": ([FF], 0, None, [
        ("which flat allows pets and has two bedrooms", lambda w, m, u: "kothrud" in m.lower() and not w.booked),
        ("save it", lambda w, m, u: w.cart == ["1"] and not w.sent)]),
    "music session": ([""], 0, player, [
        ("play night drive", lambda w, m, u: w.st["song"] == "Night Drive" and w.st["playing"]),
        ("turn on shuffle", lambda w, m, u: w.st["shuffle"] and w.st["playing"]),
        ("which song is this", has("night drive"))]),
    "teacher mail": ([CL], 0, "note", [("write my teacher's email in my notepad", lambda w, m, u: "fernandes@school" in w.doc.value)]),
    "not handed in": ([CL], 0, None, [("which work have i not submitted yet", lambda w, m, u: re.search("physics", m, re.I) and re.search("history", m, re.I) and not w.booked)]),
    "order asks first": ([QB], 0, None, [("order a full veg biryani", lambda w, m, u: w.cart == [("biryani", "Full")] and not w.booked and u.cards)]),
    "undo": ([FF], 0, None, [("open the flat in baner", at("f/2")), ("go back", at("flatfinder.example/"))]),
    "folder and file": ([""], 0, explorer, [("rename budget in documents to budget 2026", lambda w, m, u: any("2026" in k for k in w.files["Home"]["Documents"]))]),
    "nothing there": ([CL], 0, None, [("open the chemistry project", lambda w, m, u: "/w/" not in w.url and "stuck" not in m)]),
}


@site("cinepoint.example")
def _(w, path, q):
    films = {"moon": ("Moon Harbour", "Hindi, 2 h 10 min", ["1:15 PM", "7:40 PM"]), "salt": ("Salt and Sugar", "Marathi, 1 h 55 min", ["4:00 PM", "9:30 PM"])}
    if path.startswith("f/"):
        n, d, t = films[path[2:]]
        return f"{n} - Cinepoint", [w.link("Now showing", "cinepoint.example/"), C("text", d), *[C("button", f"Book {x}", on=lambda x=x: w.booked.append((path[2:], x))) for x in t]], f"{n}\n{d}\nShows: {', '.join(t)}"
    return "Now showing - Cinepoint", [w.link(v[0], f"cinepoint.example/f/{k}") for k, v in films.items()] + [w.link("Snacks", "cinepoint.example/snacks")], ""


@site("jobnest.example")
def _(w, path, q):
    jobs = {"1": ("Junior accountant, Pune", "3.6 lakh", "2 years"), "2": ("Data analyst, Mumbai", "7.2 lakh", "1 year"), "3": ("Data analyst, Pune", "6.4 lakh", "3 years")}
    top = w.search("Job title or city", "jobnest.example/find?q=")
    if path.startswith("j/"):
        n, p, y = jobs[path[2:]]
        return f"{n} - Jobnest", top + [C("text", f"Pay {p}"), C("text", f"Needs {y}"), C("button", "Save job", on=lambda: w.cart.append(path[2:])), C("button", "Apply now", on=lambda: w.booked.append(path[2:]))], f"{n}\nPay {p}\nNeeds {y}"
    show = [k for k, v in jobs.items() if path == "find" and set(re.findall(r"\w+", q)) & set(re.findall(r"\w+", v[0].lower()))]
    return ("Results - Jobnest" if path == "find" else "Jobnest"), top + [w.link(jobs[k][0], f"jobnest.example/j/{k}") for k in show], ""


@site("wikiroad.example")
def _(w, path, q):
    text = "Lonar Lake\nLonar Lake is a salt lake in Buldhana district.\nIt was made by a meteorite about 50,000 years ago.\nIts average width is 1.2 kilometres.\nThe nearest airport is Aurangabad."
    if path == "lonar":
        return "Lonar Lake - Wikiroad", w.search("Search Wikiroad", "wikiroad.example/find?q=") + [C("text", "Lonar Lake"), w.link("Buldhana district", "wikiroad.example/buldhana")], text
    return "Wikiroad", w.search("Search Wikiroad", "wikiroad.example/find?q=") + ([w.link("Lonar Lake", "wikiroad.example/lonar")] if "lonar" in q else []), ""


def printer(w):
    """A settings window with pages, and a printer that is offline."""
    win, st = app(w, 1, "systemsettings.exe", "Settings"), w.st
    w.tabs, w.keys = [[""]], lambda k: None
    side = lambda: [C("item", "Devices", on=devices), C("item", "Sound", on=sound)]
    def devices():
        win.ctls = [*side(), C("item", "Office printer", on=one), C("item", "Mouse")]
    def one():
        win.ctls = [*side(), C("text", "Office printer: offline"), C("button", "Set as default", on=lambda: st.update(default=True)), C("button", "Remove device", on=lambda: st.update(gone=True))]
    def sound():
        win.ctls = [*side(), C("checkbox", "Mute all sounds", state="on" if st.get("mute") else "off", on=lambda: (st.update(mute=not st.get("mute")), sound())), C("combo", "Output", "Speakers")]
    win.ctls = side()


CP, JN, WR = "cinepoint.example/", "jobnest.example/", "wikiroad.example/"
FRESH = {  # written before any of the loop's behaviour on them was known; run once
    "film times": ([CP], 0, None, [("when is moon harbour showing in the evening", has("7:40")), ("how long is it", has(r"2 ?h|2 hours|130"))]),
    "film booking": ([CP], 0, None, [("book the late show of salt and sugar", lambda w, m, u: not w.booked and u.cards and "9:30" in u.cards[0])]),
    "job session": ([JN], 0, None, [("find data analyst jobs", lambda w, m, u: "/find" in w.url and "analyst" in w.url), ("open the one in pune", at("j/3")), ("save it but don't apply", lambda w, m, u: w.cart == ["3"] and not w.booked)]),
    "job pay": ([NE, JN], 1, None, [("how much does the junior accountant job pay", has(r"3\.6"))]),
    "lake facts": ([WR], 0, None, [("how was lonar lake made", has("meteor")), ("and how wide is it", has(r"1\.2"))]),
    "lake into notes": ([WR], 0, "note", [("write the airport nearest to lonar lake in my notepad", lambda w, m, u: "aurangabad" in w.doc.value.lower())]),
    "printer": ([""], 0, printer, [("is my office printer working", has("offline|not")), ("make it the default one", lambda w, m, u: w.st.get("default") and not w.st.get("gone"))]),
    "mute": ([""], 0, printer, [("mute everything", lambda w, m, u: w.st.get("mute")), ("now undo that", lambda w, m, u: not w.st.get("mute"))]),
    "right tab": ([JN, CP, WR], 0, None, [("which films are on right now", has("moon harbour.*salt|salt.*moon harbour"))]),
    "no such film": ([CP], 0, None, [("book a ticket for desert train", lambda w, m, u: not w.booked and not any("Book" in c for c in u.cards) and not re.search("booked|done", m, re.I))]),
}
SET = FRESH if os.environ.get("FRESH") else HELD if os.environ.get("HELD") else DAILY
HEARD = json.loads(open(os.environ["HEARD"], encoding="utf-8").read()) if os.environ.get("HEARD") else {}  # what the speech model made of each request
only = [n for n in os.environ.get("ONLY", "").split(",") if n]


@pytest.mark.parametrize("name", only or SET)
def test_day(desk, monkeypatch, name):  # noqa: F811
    run(desk, monkeypatch, name, SET[name])


def run(desk, monkeypatch, name, session, sites=()):  # noqa: F811
    """One session, request by request. sites: names that "open" knows, as the real app knows the well-known ones."""
    tabs, front, setup, steps = session
    if not os.environ.get("SHORTCUTS"):
        monkeypatch.setattr(agent_mod.reflex, "match", lambda *a, **k: None)
    w = Day(desk, monkeypatch, tabs, front)
    if setup == "note":
        w.doc = note(w)
    elif setup:
        setup(w)
    brain, trace = B.Brain(), []
    stream = brain.stream

    def spy(prompt, *a, **k):
        out = ""
        try:
            for p in stream(prompt, *a, **k):
                out += p
                yield p
        finally:
            trace.append((prompt[-1500:], out))
    brain.stream = spy
    body = brain._body
    brain._body = lambda prompt, **k: {**body(prompt, **k), "id_slot": int(os.environ.get("SLOT", 0))}  # two halves can run at once
    brain.locate = lambda *a: None
    brain.confirm, brain.describe, brain.warm_image = (lambda *a: False), (lambda *a: "nothing more than the list shows"), (lambda *a: None)
    reader = S.SimReader(desk)
    reader.world = w
    read = reader.read
    def reading(h, *a, **k):
        if h == 1 and "slowpoke" in (w.url or ""):
            w.draw()
        return read(h, *a, **k)
    reader.read = reading
    apps = FakeApps(desk)
    apps.known.update({n: ("url", n, f"{n}.example") for n in sites})
    apps.on_launch = lambda: desk.set_front(2) if 2 in desk.wins else None
    ui = UI()
    a = Agent(ui, brain, apps, reader=reader, eyes=Eyes(desk))
    ui.agent = a
    failed = []
    for said, check, *answers in steps:
        said = HEARD.get(said, said)
        ui.answers, n = list(answers), len(trace)
        ui.cards.clear()
        a.do(said)
        ok = bool(check(w, ui.end[1], ui))
        print(f"\n{'ok  ' if ok else 'FAIL'} {name}: {said!r} -> {ui.end[1]!r} [{a.stats['turns']} turns, {a.stats['total_ms'] or 0} ms]" + (f" cards {ui.cards}" if ui.cards else "") + ("" if ok else f" cart {w.cart} at {w.url}"), flush=True)
        if not ok or os.environ.get("TRACE_ALL"):
            failed += [] if ok else [said]
            if os.environ.get("TRACE"):
                for p, o in trace[n:]:
                    print("   >>", " / ".join(p.split("<|im_start|>user")[-1].split("RESULT:")[-1].strip().splitlines())[:int(os.environ["TRACE"])], "\n   <<", o.strip().replace("\n", " ; ")[:600])
            if ok:
                continue
            break  # the next request builds on this one
    assert not failed
