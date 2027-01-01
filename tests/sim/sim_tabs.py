"""Going back and forth between tabs, and remembering what was done in each. Invented sites in memory; nothing real is touched.

    python -m pytest -q -s tests/sim/sim_tabs.py            the set used while fixing      (model server must be running)
    HELD=1 python -m pytest -q -s tests/sim/sim_tabs.py     kept aside: run only to check, never to tune

ONLY, TRACE and SHORTCUTS work as in sim_daily."""
import os

import pytest

from tests.sim.sim_daily import CL, CP, FF, JN, LB, NE, QB, SO, WP, WR, at, has, run
from tests.unit.test_agent import desk  # noqa: F401

TB, RS, SH, PO, SK = "tunebox.example/", "rasoi.example/", "shoply.example/", "post.example/", "skycast.example/"
on = lambda tab, page: lambda w, m, u: w.cur == tab and w.url.endswith(page)

# name: (tabs, tab in front, setup, [(request, check, *answers to cards)])
TABS = {
    "video and recipe": ([TB, RS], 0, None, [
        ("play the raj gupta dil se video", on(0, "watch/v3")),
        ("now go to the rasoi tab and open paneer tikka", on(1, "r/paneer-tikka")),
        ("how long does it take", has("50")),
        ("go back to the video and pause it", lambda w, m, u: w.cur == 0 and w.paused and w.url.endswith("watch/v3")),
        ("what was the cooking time again", lambda w, m, u: "50" in m and w.url.endswith(("watch/v3", "paneer-tikka")))]),
    "shop and mail": ([SH, PO], 0, None, [
        ("open the city backpack", on(0, "p/b2")),
        ("in the other tab open the mail from asha", on(1, "m/m1")),
        ("go back to the first tab and add it to the basket", lambda w, m, u: w.cart == ["b2"] and w.cur == 0 and not w.booked),
        ("now reply to her that the terrace is fine", lambda w, m, u: w.cur == 1 and w.draft and "terrace" in w.draft.value.lower() and not w.sent)]),
    "three tabs": ([TB, SK, WP], 0, None, [
        ("what will the weather be in shimla tomorrow", has("7|snow")),
        ("how much was my november bill", has("1,?655")),
        ("how cold did you say it gets in shimla", has(r"\b[79]\b")),
        ("play street food of lucknow in the first tab", on(0, "watch/v1"))]),
    "same shop twice": ([SO + "s/s1", SO + "s/s2"], 0, None, [
        ("how much is this one", has("3,?499")),
        ("and the one in the other tab", has("4,?299")),
        ("add the cheaper one in size 8 to my cart", lambda w, m, u: w.cart == [("s1", "8")])]),
    "opened by voice": ([""], 0, None, [
        ("open tunebox and search for akash verma", lambda w, m, u: "tunebox" in w.url and "akash" in w.url),
        ("open rasoi in a new tab and find dal", lambda w, m, u: len(w.tabs) == 2 and w.cur == 1 and "dal" in w.url),
        ("go back to tunebox and open the interview", on(0, "watch/v6")),
        ("close the recipe tab", lambda w, m, u: len(w.tabs) == 1 and "tunebox" in w.url)]),
    "carry over": ([WP, LB], 0, None, [
        ("open the december bill", on(0, "b/0")),
        ("go to my mail and open the one from the landlord", on(1, "m/r1")),
        ("write him a reply with the amount of that bill", lambda w, m, u: w.draft and "1,910" in w.draft.value.replace("1910", "1,910") and not w.sent)]),
}

HELD = {  # written together with the ones above, and not looked at while fixing
    "jobs and films": ([JN, CP], 0, None, [
        ("find data analyst jobs", lambda w, m, u: w.cur == 0 and "analyst" in w.url),
        ("go to the cinema tab and tell me when salt and sugar is on", has("4:00|4 pm|9:30")),
        ("go back and open the mumbai one", on(0, "j/2")),
        ("save it", lambda w, m, u: w.cart == ["2"] and not w.booked),
        ("what time was the early show", has("4"))]),
    "homework and flats": ([CL, FF], 0, None, [
        ("when is the physics report due", has("3")),
        ("in the flats tab open the one in aundh", on(1, "f/3")),
        ("go back to the first tab and open the history essay", on(0, "w/b")),
        ("what was the rent of that flat", has("18,?500"))]),
    "food and mail": ([QB + "menu", LB], 0, None, [
        ("open the masala dosa", on(0, "d/dosa")),
        ("check when neha wants to call in my mail tab", has("3")),
        ("go back to the food and add a large one", lambda w, m, u: w.cart == [("dosa", "Large")] and w.cur == 0 and not w.booked)]),
    "news in between": ([NE, WR, TB], 1, None, [
        ("open the page about lonar lake", on(1, "lonar")),
        ("go to tunebox and play the stand-up special", on(2, "watch/v4")),
        ("go back to the lake and tell me how wide it is", lambda w, m, u: w.cur == 1 and "1.2" in m),
        ("pause the video", lambda w, m, u: w.paused)]),
    "two mails": ([LB, PO], 0, None, [
        ("open the invoice from rahul mehta", on(0, "m/r2")),
        ("open my bill mail in the other tab", on(1, "m/m2")),
        ("which of the two is higher", has("18,?400|invoice|rahul"))]),
}
SET = HELD if os.environ.get("HELD") else TABS
only = [n for n in os.environ.get("ONLY", "").split(",") if n]


@pytest.mark.parametrize("name", only or SET)
def test_tabs(desk, monkeypatch, name):  # noqa: F811
    run(desk, monkeypatch, name, SET[name], sites=("tunebox", "rasoi", "shoply", "wattpay"))
