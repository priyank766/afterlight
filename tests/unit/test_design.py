"""One check for each rule of docs/design.md that needs no model."""
import pytest

from afterlight.agent import loop as A
from afterlight.agent import reflex
from afterlight.agent.memory import Memory
from tests.unit.test_agent import Ctl, buttons, desk, finish, make, wait_for  # noqa: F401  (desk is the fixture)
from afterlight.screen.perceive import Element, Snapshot


def el(i, role, name, value="", state="", password=False):
    return Element(i, role, name, value, (0, i, 10, i + 5), True, password, False, state)


def page(title, *els, hwnd=1, app="chrome.exe"):
    return Snapshot(hwnd, title, app, (0, 0, 900, 900), list(els))


TABS = [el(4, "tab", "Lo-fi mix - YouTube", state="selected"), el(5, "tab", "Bill December - Wattpay"), el(6, "tab", "Inbox (3) - Gmail")]


# ------------------------------------------------------------ memory
def test_a_request_is_remembered_with_its_tab_and_what_the_page_said():
    m = Memory()
    bill = page("Bill December - Wattpay - Google Chrome", el(1, "text", "December 2026: Rs 1,910"), *TABS)
    m.see(bill)
    m.add("open the december bill", "open the december bill", "The bill is open.", bill, True)
    talk = m.talk("reply with the amount of that bill", page("Lo-fi mix - YouTube - Google Chrome", *TABS))
    assert "Bill December - Wattpay" in talk and "tab 5" in talk and "1,910" in talk and "1,910" in m.facts()


def test_old_and_private_pages_are_not_used():
    now = [0.0]
    m = Memory(lambda: now[0])
    m.see(page("Sign in", el(1, "text", "code 4471"), el(2, "edit", "Password", password=True)))
    m.see(page("Shop", el(1, "text", "Rs 640")))
    m.add("a", "a", "b", page("Shop"), True)
    assert "4471" not in m.facts() and "640" in m.facts()
    now[0] = 31 * 60
    assert not m.facts() and not m.talk("a", page("Shop"))


def test_its_own_typing_is_no_proof():
    m = Memory()
    m.see(page("Results", el(1, "text", "No results for 98765")), skip={"98765"})
    assert "98765" not in m.facts()


def test_unfinished_is_told_apart_and_can_be_forgotten():
    m = Memory()
    m.add("add it", "add size 8 to the cart", "Stopped", page("Shop"), False, "clicked Size 8")
    assert m.unfinished().want == "add size 8 to the cart" and "NOT FINISHED" in m.talk("x", page("Y"))
    m.forget()
    assert m.unfinished() is None and not m.talk("x", page("Y"))


# ------------------------------------------------------------ speed: tabs need no model
@pytest.mark.parametrize("said, tab, rest", [
    ("go to the second tab", 5, ""), ("go back to the first tab and pause the video", 4, "pause the video"), ("switch to the gmail tab", 6, ""),
    ("go back to youtube", 4, ""), ("go back to wattpay and open the november bill", 5, "open the november bill"), ("in the gmail tab open the mail from asha", 6, "open the mail from asha")])
def test_tabs_switch_at_once(said, tab, rest):
    cmds, left = reflex.match(said, page("x", *TABS))
    assert (cmds[0].op, cmds[0].id, left) == ("click", tab, rest)


@pytest.mark.parametrize("said", ["go back to the shoes and add them", "go to the seventh tab", "go to the other tab"])
def test_unclear_tabs_are_left_to_the_model(said):
    assert reflex.match(said, page("x", *TABS)) is None


def test_the_other_tab_of_two():
    assert reflex.match("go to the other tab", page("x", *TABS[:2]))[0][0].id == 5


# ------------------------------------------------------------ long tasks and replies
@pytest.mark.parametrize("said, n", [
    ("open the bill", 1), ("search for salt and sugar", 1), ("open the bill and tell me the amount", 2),
    ("open wattpay, find the december bill, then go to gmail and write the amount to my landlord", 4)])
def test_parts(said, n):
    assert len(A.parts(said)) == n


@pytest.mark.parametrize("text, shown", [
    ("I could not find it on Tunebox. Ask if you want to try a different approach.", "I could not find it on Tunebox."),
    ("it takes 50 minutes. Let me know if you need more.", "It takes 50 minutes."), ("Asked Rahul for the invoice.", "Asked Rahul for the invoice.")])
def test_replies_hold_the_result_only(text, shown):
    assert A.reply(text) == shown


@pytest.mark.parametrize("said, yes", [("continue", True), ("okay carry on", True), ("try again", True), ("continue to checkout", False)])
def test_what_continue_means(said, yes):
    assert bool(A._RESUME.fullmatch(said)) is yes


# ------------------------------------------------------------ voice
@pytest.mark.parametrize("said, name", [("open the flat in Vayner", "Baner"), ("go back to what pay", "Wattpay"), ("order a full veg biryami", "biryani"), ("open the second one", None), ("search for running shoes", None)])
def test_a_misheard_name_is_matched_to_the_screen(said, name):
    from afterlight.voice.mishearing import misheard
    got = misheard(said, ["2 bedroom, Baner, 31,000", "Wattpay", "Veg biryani, Rs 210", "Search shoes", "My orders"])
    assert [t for _, t in got] == ([name] if name else [])


# ------------------------------------------------------------ control: speaking while a task runs
def running(desk, *replies):
    a = make(desk, ["click 1\n", 3.0, "click 2\nnext\n"], *replies, ctls=buttons("Play", "Pause"))
    a.start()
    a.heard("press play and then pause")
    wait_for(lambda: desk.did("invoke"))
    a.talk_started()
    return a


def test_a_hold_without_words_does_not_lose_the_task(desk):
    a = running(desk, "done both\n")
    a.heard("")
    finish(a)
    assert a.ui.end[1] == "Both" and "REQUEST: press play and then pause" in a.brain.prompts[1] and "Already done" in a.brain.prompts[1]


def test_also_is_done_after_the_running_task(desk):
    a = running(desk, "done both\n", "done third\n")
    a.heard("also tell me the time")
    wait_for(lambda: any(s[1] == "Third" for s in a.ui.states), 6)
    assert "REQUEST: press play" in a.brain.prompts[1] and "REQUEST: tell me the time" in a.brain.prompts[2]


def test_stop_ends_it_and_continue_picks_it_up(desk):
    a = running(desk, "done both\n")
    a.heard("stop")
    wait_for(lambda: a.memory.turns)
    assert a.ui.end[0] == "stopped" and len(a.brain.prompts) == 1
    a.heard("continue")
    wait_for(lambda: any(s[1] == "Both" for s in a.ui.states), 6)
    assert "REQUEST: press play and then pause" in a.brain.prompts[1]


# ------------------------------------------------------------ memory: what the user asked to be remembered
def test_remember_lasts_and_reaches_the_model(desk, tmp_path):
    from afterlight.agent.memory import Told
    a = make(desk, "done ok\n", ctls=buttons("Play"))
    a.told = Told(tmp_path / "r.json")
    a.do("remember that my landlord is Mr Kulkarni")
    assert not a.brain.prompts and "Kulkarni" in a.names_on_screen() + a.told.items[0].split()
    a.told = Told(tmp_path / "r.json")
    a.do("what is the name of my landlord")
    assert "my landlord is Mr Kulkarni" in a.brain.prompts[0]
    a.do("forget everything")
    assert not Told(tmp_path / "r.json").items


def test_secrets_are_not_remembered(desk):
    a = make(desk, ctls=buttons("Play"))
    a.do("remember that my bank password is hunter2")
    assert not a.told.items and "don't keep" in a.ui.end[1]


# ------------------------------------------------------------ not going round in circles
def test_a_notice_over_the_page_is_pointed_out():
    from afterlight.screen import perceive
    assert perceive.in_the_way(page("Flats", el(1, "text", "Get the app"), el(2, "button", "Install app"), el(3, "button", "Not now"))).id == 3
    assert perceive.in_the_way(page("Flats", el(1, "button", "Close"), el(2, "button", "Notes"))) is None


@pytest.mark.parametrize("text, nothing", [("No such place", True), ("No results for bill", True), ("0 results", True), ("We couldn't find that", True), ("12 results", False), ("No lift, third floor", False)])
def test_an_empty_search_is_recognised(text, nothing):
    from afterlight.screen import perceive
    assert perceive.found_nothing(page("x", el(1, "text", text))) is nothing


def test_save_on_a_web_page_is_the_pages_own_button():
    assert reflex.match("save it", page("Job", el(1, "button", "Save job"))) is None
    assert reflex.match("save it", page("a.txt - Notepad", app="notepad.exe"))[0][0].text == "ctrl+s"


# ------------------------------------------------------------ no more and no less than was asked
def test_pause_is_not_pressed_to_play(desk):
    a = make(desk, "click 1\ndone playing\n", "done It is playing\n", ctls=buttons("Pause", "Next"))
    a.do("play the rain song")
    assert not desk.did("invoke") and "was not pressed" in a.brain.prompts[1]


def test_pause_is_pressed_to_pause(desk):
    a = make(desk, "click 1\nnext\n", "done It is paused\n", ctls=buttons("Pause", "Next"))
    a.do("pause what is playing")
    assert desk.did("invoke") == [("Pause",)]


def test_opening_a_mail_is_not_answering_it(desk):
    a = make(desk, "need reply to the mail | here Reply | exact\nclick 1\nnext\n", "done It is open\n", ctls=buttons("Reply"))
    a.do("open the mail from asha")
    assert not desk.did("invoke") and "did not ask to reply" in a.brain.prompts[1]


@pytest.mark.parametrize("said, tab, rest", [("play street food in the first tab", 4, "play street food"), ("find the invoice in my gmail tab", 6, "find the invoice"), ("open my bill in the second tab", 5, "open my bill")])
def test_the_tab_may_come_last(said, tab, rest):
    cmds, left = reflex.match(said, page("x", *TABS))
    assert (cmds[0].id, left) == (tab, rest)


@pytest.mark.parametrize("said, name", [("add the cheaper one to my cart", "Runlite"), ("open the more expensive one", "Swift Pro"), ("open the first one", None)])
def test_prices_are_compared_by_code(said, name):
    from afterlight.agent.memory import compared
    out = compared(said, "- a -> It is Rs 3,499.\n- b -> Swift Pro shoes cost Rs 4,299, and Runlite shoes cost Rs 3,499.")
    assert f"{name} shoes" in out and "one" not in out if name else out == said


def test_a_typed_search_that_finds_nothing_points_to_the_other_tabs(desk):
    a = make(desk, "type 3 shimla\nclick 4\nnext\n", "done I could not find it\n", "done I could not find it\n",
             ctls=[Ctl(1, "tab", "Videos"), Ctl(2, "tab", "Weather"), Ctl(3, "edit", "Search"), Ctl(4, "button", "Go"), Ctl(5, "text", "No results")])
    a.do("what is the weather in shimla")
    assert "search found nothing" in a.brain.prompts[1] and "Weather" in a.brain.prompts[1]


def test_the_button_beside_the_field_it_named_is_pressed(desk):
    a = make(desk, "need weather in Shimla | here Enter a city | exact\nclick 2\nnext\n", "done It is 7 C\n", ctls=[Ctl(1, "edit", "Enter a city"), Ctl(2, "button", "Search")])
    a.do("what is the weather in shimla")
    assert desk.did("invoke") == [("Search",)]


def test_a_greyed_out_button_says_what_is_missing(desk):
    add = Ctl(2, "button", "Add to cart")
    add.enabled = False
    a = make(desk, "click 2\n", "done It needs a size\n", ctls=[Ctl(1, "radio", "Size 9"), add])
    a.do("add this to my cart")
    assert "greyed out" in a.brain.prompts[1] and "Size 9" in a.brain.prompts[1]


def test_sending_belongs_to_a_reply(desk):
    a = make(desk, "need send the reply | here Send | exact\nclick 1\nnext\n", "done It is sent\n", ctls=buttons("Send"))
    a.do("reply to him that tuesday is fine")
    assert not any("did not ask to send" in p for p in a.brain.prompts)


@pytest.mark.parametrize("text, said, echo", [
    ("Lonar Lake Airport", "write the airport nearest to lonar lake in my notepad", True), ("Aurangabad", "write the airport nearest to lonar lake in my notepad", False),
    ("buy milk and eggs", "write buy milk and eggs in the notepad", False), ("Milk, eggs", "write down milk eggs in my notes", False)])
def test_the_request_in_other_words_is_no_answer(text, said, echo):
    from afterlight.agent.loop import echoes
    assert echoes(text, said) is echo


def test_a_reply_has_no_remarks_to_itself():
    from afterlight.agent.loop import reply
    assert reply("Done I could not find it. I will say done.") == "I could not find it."
    assert reply("I need to sign in first") and reply("The reply was sent.") == "The reply was sent."


def test_the_song_asked_for_is_pointed_out_when_another_plays(desk):
    a = make(desk, "click 2\n", "done It plays\n", ctls=[Ctl(1, "item", "Night Drive"), Ctl(2, "button", "Pause")])
    a.do("play night drive")
    assert "click 1 ('Night Drive')" in a.brain.prompts[1]


def test_the_sign_in_reply_is_whole():
    from afterlight.agent.loop import reply
    text = "This needs you to sign in. Do that on the page, then ask me again"
    assert reply(text) == text


# ------------------------------------------------------------ several things in one request

def flats(desk, *replies, said):
    """A list of flats, each on a page of its own with a button to save it."""
    a = make(desk, *replies, ctls=[])
    win = desk.wins[1]
    win.app, win.title = "chrome.exe", "Flats - Finder"
    def show(title, ctls):
        def go():
            win.title, win.ctls = title, ctls
        return go
    save = lambda i: Ctl(i, "button", "Save this flat")
    back = Ctl(20, "link", "Back to results")
    home = [Ctl(1, "link", "2 rooms, Aundh", on=show("2 rooms, Aundh - Finder", [save(11), back])),
            Ctl(2, "link", "1 room, Baner", on=show("1 room, Baner - Finder", [save(12)]))]
    back.on = show("Flats - Finder", home)
    win.ctls = home
    a.do(said)
    return a


def test_a_page_is_not_left_before_its_button_is_pressed(desk):
    a = flats(desk, "click 1\nnext\n", "click 20\nnext\n", "click 11\nclick 20\nnext\n", "click 2\nnext\n", "click 12\nnext\n", "done Both are saved\n",
              said="save the flat in aundh and the one in baner")
    assert "was not pressed" in a.brain.prompts[2] and desk.did("invoke").count(("Save this flat",)) == 2


def test_what_was_asked_to_be_opened_is_opened_before_going_on(desk):
    a = make(desk, "click 3\nnext\n", "done Opened it\n", ctls=[Ctl(1, "link", "Bill, October 2026"), Ctl(2, "link", "Bill, November 2026"), Ctl(3, "link", "Support")])
    a.do("open my october bill and then open the support page")
    assert desk.did("invoke")[0] == ("Bill, October 2026",) and "Now go on with the next part" in a.brain.prompts[1]


@pytest.mark.parametrize("said, presses", [("turn on shuffle and then pause it", 1), ("pause it and then play it again", 2)])
def test_its_own_pause_is_not_undone(desk, said, presses):
    b = Ctl(1, "button", "Pause")
    b.on = lambda: setattr(b, "name", "Play" if b.name == "Pause" else "Pause")
    a = make(desk, "click 1\nnext\n", "click 1\nnext\n", "done It is so\n", ctls=[b])
    a.do(said)
    assert len(desk.did("invoke")) == presses


def test_looking_around_to_choose_is_not_held_up(desk):
    a = flats(desk, "click 1\nnext\n", "click 20\nnext\n", "done Aundh costs less\n", said="which is the cheapest flat, the one in aundh or in baner")
    assert not any("not pressed" in p for p in a.brain.prompts)


def test_names_come_from_the_model_that_was_told_them():
    from afterlight.voice.ears import with_names
    names = ["Neha", "Baner", "Lonar Lake", "Rahul Mehta"]
    assert with_names("Copy the link Niha sent.", "copy the link Neha sent", names) == "Copy the link Neha sent."
    assert with_names("Open the flat in Vayner.", "open the flat in Baner", names) == "Open the flat in Baner."
    assert with_names("Book the late show.", "book the lake show", names) == "Book the late show."  # not about Lonar Lake
    assert with_names("Stop.", "Rahul Mehta", names) == "Stop."  # sounds nothing like it
