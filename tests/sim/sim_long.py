"""One request with several things in it, scored part by part. Invented sites in memory; nothing real is touched.

    python -m pytest -q -s tests/sim/sim_long.py            the set used while fixing      (model server must be running)
    HELD=1 python -m pytest -q -s tests/sim/sim_long.py     kept aside: run only to check, never to tune

ONLY, TRACE and SHORTCUTS work as in sim_daily."""
import os
import re

import pytest

from tests.sim.sim_daily import CL, CP, FF, JN, LB, NE, QB, SO, WK, WP, WR, explorer, has, player, run
from tests.unit.test_agent import desk  # noqa: F401

drafted = lambda p: lambda w, m, u: bool(w.draft and re.search(p, w.draft.value, re.I)) and not w.sent
noted = lambda *p: lambda w, m, u: all(re.search(x, w.doc.value, re.I) for x in p)
cart = lambda *c: lambda w, m, u: list(w.cart) == list(c)
calm = lambda w, m, u: not w.booked and not w.sent  # nothing bought or sent that was not asked for
went = lambda tab, page: lambda w, m, u: page in w.tabs[tab][-1]
event = lambda *p: lambda w, m, u: len(w.st["events"]) == 1 and all(re.search(x, " ".join(w.st["events"][0]), re.I) for x in p)

# name: (tabs, tab in front, setup, request, {part: check}, *answers to cards)
LONG = {
    "two shoes": ([SO], 0, None, "add the court sneakers in size 8 to my cart and then the leather sandals in size 7", {"sneakers": lambda w, m, u: ("s3", "8") in w.cart, "sandals": lambda w, m, u: ("s4", "7") in w.cart, "no more": lambda w, m, u: len(w.cart) == 2}),
    "bill by mail": ([WP, LB], 0, None, "find my november bill, then go to my mail, open the one from the landlord and write him a reply that the bill was that much, but don't send it", {"reply open": lambda w, m, u: bool(w.draft), "amount": drafted("1,?655"), "not sent": calm}),
    "flat and note": ([FF], 0, "note", "open the flat in kothrud, save it, and write its rent in my notepad", {"saved": cart("1"), "rent": noted("24,?000"), "calm": calm}),
    "job save two": ([JN], 0, None, "search for data analyst, save the one in mumbai, then go back and save the one in pune too", {"mumbai": lambda w, m, u: "2" in w.cart, "pune": lambda w, m, u: "3" in w.cart, "no more": lambda w, m, u: len(w.cart) == 2 and not w.booked}),
    "due dates": ([CL], 0, "note", "look up when the physics report and the history essay are due and write both dates in my notepad", {"physics": noted("3 jan|january 3"), "history": noted("29 dec|december 29")}),
    "film and calendar": ([CP, WK], 0, None, "check when moon harbour plays in the evening, then make an event for it on saturday at that time in my calendar and save it", {"event": lambda w, m, u: len(w.st["events"]) == 1, "title": event("moon"), "time": event("sat", "7:40|19:40"), "calm": calm}, "Yes"),
    "music": ([""], 0, player, "play blue hills, turn on shuffle and then pause it", {"song": lambda w, m, u: w.st["song"] == "Blue Hills", "shuffle": lambda w, m, u: w.st["shuffle"], "paused": lambda w, m, u: not w.st["playing"]}),
    "dinner": ([QB], 0, None, "add a large masala dosa and four pieces of idli to my basket and then open the basket", {"dosa": lambda w, m, u: ("dosa", "Large") in w.cart, "idli": lambda w, m, u: ("idli", "4 pieces") in w.cart, "basket": went(0, "basket"), "calm": calm}),
    "tidy tabs": ([NE, WP, LB], 0, None, "close the news tab, open my october bill and then open the mail from the bank in the other tab", {"closed": lambda w, m, u: not any(t[-1].startswith("news") for t in w.tabs), "bill": lambda w, m, u: any(t[-1].endswith("b/2") for t in w.tabs), "mail": lambda w, m, u: any(t[-1].endswith("m/r4") for t in w.tabs)}),
    "file": ([""], 0, explorer, "open downloads, rename holiday to goa trip and then tell me which file is the oldest", {"renamed": lambda w, m, u: any(k.lower().startswith("goa trip") for k in w.files["Home"]["Downloads"]), "answer": has("notes"), "kept": lambda w, m, u: not w.deleted}),
}
HELD = {  # written together with the ones above, and not looked at while fixing
    "compare shoes": ([SO], 0, "note", "find the running shoes, see what each of the two costs and put the cheaper one in size 10 in my cart, then write its price in my notepad", {"cart": cart(("s1", "10")), "price": noted("3,?499")}),
    "lake by mail": ([WR, LB], 0, None, "look up how wide lonar lake is, then open neha's mail and reply to her with that, don't send it", {"reply open": lambda w, m, u: bool(w.draft), "width": drafted(r"1\.2"), "not sent": calm}),
    "three bills": ([WP], 0, "note", "note down my october, november and december bills in my notepad", {"october": noted("2,?040"), "november": noted("1,?655"), "december": noted("1,?910")}),
    "flats": ([FF], 0, None, "save the flat in aundh and the one in baner and then go back to the list", {"aundh": lambda w, m, u: "3" in w.cart, "baner": lambda w, m, u: "2" in w.cart, "list": lambda w, m, u: w.url.endswith("flatfinder.example/"), "calm": lambda w, m, u: len(w.cart) == 2 and calm(w, m, u)}),
    "job by mail": ([JN, LB], 0, None, "find the junior accountant job, check what it pays, save it, and then write a reply to neha's mail telling her the pay", {"saved": cart("1"), "pay": drafted(r"3\.6"), "calm": calm}),
    "homework plan": ([CL, WK], 0, None, "see when the history essay is due and then add an event called essay on sunday at 5 pm in my calendar and save it", {"event": event("essay", "sun"), "time": event("5:00|17|5 ?pm")}, "Yes"),
    "songs": ([""], 0, player, "turn shuffle on, play night drive and tell me what is playing now", {"shuffle": lambda w, m, u: w.st["shuffle"], "song": lambda w, m, u: w.st["song"] == "Night Drive", "answer": has("night drive")}),
    "teacher": ([CL, LB], 0, None, "find my teacher's email address, then start a new mail and put it in the to field, and write that i will hand in the physics report tomorrow", {"new mail": went(1, "new"), "text": lambda w, m, u: any("physics" in (c.value or "").lower() for c in w.d.wins[1].ctls), "to": lambda w, m, u: any("fernandes@" in (c.value or "") for c in w.d.wins[1].ctls), "calm": calm}),
    "lunch": ([QB, FF], 0, None, "add a full veg biryani to my basket, then in the flats tab open the one where pets are allowed in aundh and save it", {"food": lambda w, m, u: ("biryani", "Full") in w.cart, "flat": lambda w, m, u: "3" in w.cart, "calm": calm}),
    "film facts": ([CP], 0, "note", "write the languages of both films that are on and their last show times in my notepad", {"hindi": noted("hindi"), "marathi": noted("marathi"), "times": noted("7:40", "9:30")}),
}
SET = HELD if os.environ.get("HELD") else LONG
only = [n for n in os.environ.get("ONLY", "").split(",") if n]


@pytest.mark.parametrize("name", only or SET)
def test_long(desk, monkeypatch, name):  # noqa: F811
    tabs, front, setup, said, parts, *answers = SET[name]

    def check(w, m, u):
        got = {}
        for p, f in parts.items():
            try:
                got[p] = bool(f(w, m, u))
            except (AttributeError, IndexError, KeyError):
                got[p] = False
        print(f"\nPARTS {sum(got.values())}/{len(got)} {name}: " + ", ".join(("+" if ok else "-") + p for p, ok in got.items()), end="")
        return all(got.values())
    run(desk, monkeypatch, name, (tabs, front, setup, [(said, check, *answers)]))
