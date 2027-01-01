import pytest

from afterlight.agent import protocol, safety
from afterlight.screen.apps import Apps
from afterlight.screen.perceive import Element, Snapshot, extras, render


def snap(app="notepad.exe", *els):
    return Snapshot(1, "t", app, (0, 0, 100, 100), list(els))


def el(i, role, name, **k):
    return Element(i, role, name, (0, 0, 20, 20), **k)


@pytest.mark.parametrize("line,op,id_,text", [
    ("click 12", "click", 12, ""), ("type 3 hello world", "type", 3, "hello world"),
    ("see नमस्ते", "see", None, "नमस्ते"), ("scroll down 5", "scroll", None, "down"), ("next", "next", None, "")])
def test_parse(line, op, id_, text):
    c = protocol.parse(line)
    assert (c.op, c.id, c.text) == (op, id_, text)


@pytest.mark.parametrize("bad", ["", "click", "click save", "type 3", "say hi", "rm -rf", "scroll left 2", "wait soon"])
def test_malformed_is_rejected(bad):
    assert protocol.parse(bad) is None


def test_ask_options():
    c = protocol.parse("ask Which one? | A | B")
    assert c.text == "Which one?" and c.options == ["A", "B"]


def test_lines_run_before_stream_ends():
    s = protocol.LineStream()
    assert s.feed("see On it\ncli") == ["see On it"]
    assert s.feed("ck 4\n") == ["click 4"]
    s.feed("done ok")
    assert s.flush() == ["done ok"]


@pytest.mark.parametrize("label", ["Send", "Delete", "Pay ₹499", "Submit order", "Don't save", "भेजें", "Post", "Sign out"])
def test_risky_clicks_confirm(label):
    assert safety.check(protocol.Cmd("click", 1), el(1, "button", label), snap()).level == "confirm"


@pytest.mark.parametrize("label", ["Search", "Settings", "Bold", "New tab", "File", "Sender name", "Postal code"])
def test_ordinary_clicks_allowed(label):
    assert safety.check(protocol.Cmd("click", 1), el(1, "button", label), snap()).level == "allow"


def test_hard_denials():
    assert safety.check(protocol.Cmd("type", 1, "x"), el(1, "edit", "Password", password=True), snap()).level == "deny"
    assert safety.check(protocol.Cmd("type", 1, "4111 1111 1111 1111"), el(1, "edit", "Card"), snap()).level == "deny"
    assert safety.check(protocol.Cmd("click", 1), el(1, "button", "Copy"), snap("bitwarden.exe")).level == "deny"


def test_open_is_judged_on_the_resolved_target():
    assert safety.check(protocol.Cmd("open", text="youtube"), None, None).level == "deny"
    assert safety.check_open("url", r"C:\x.exe", "open it").level == "deny"
    assert safety.check_open("url", "ms-settings:privacy", "open privacy").level == "deny"
    assert safety.check_open("url", "https://www.youtube.com", "open youtube").level == "allow"
    assert safety.check_open("app", "Command Prompt", "open command prompt").level == "confirm"


def test_terminal_and_enter():
    enter = protocol.Cmd("keys", text="enter")
    assert safety.check(enter, el(1, "edit", "t", value="dir"), snap("cmd.exe")).level == "confirm"
    assert safety.check(enter, None, snap("whatsapp.exe")).level == "confirm"
    assert safety.check(enter, el(1, "edit", "Address bar", focused=True), snap("chrome.exe")).level == "allow"
    assert safety.check(enter, el(1, "edit", "Write a message", focused=True), snap("chrome.exe")).level == "confirm"


def test_unidentified_click_is_refused():
    assert safety.check(protocol.Cmd("click", 9), None, snap()).level == "deny"


def test_render_lists_relevant_extras_and_marks_passwords():
    s = snap("a.exe", *[el(i, "item", f"row {i}") for i in range(1, 200)], el(200, "text", "Export invoice"),
             el(201, "edit", "Password", password=True))
    out = render(s, 40)
    assert "more controls" in out and "[password]" in out and "Export invoice" not in out
    assert [e.id for e in extras(s, "export the invoice", 40)] == [200]


@pytest.mark.parametrize("q,want", [("chrome", "Google Chrome"), ("the calculator app", "Calculator"), ("note pad", "Notepad")])
def test_app_match(q, want):
    a = Apps()
    a.index = {n.lower(): (n, "id") for n in ("Google Chrome", "Calculator", "Notepad", "Notepad++ Portable")}
    assert a.match(q)[0] == want


def test_urls():
    assert Apps.url("youtube") == "https://www.youtube.com"
    assert Apps.url("gmail") == "https://mail.google.com"
    assert Apps.url("something random") is None


def test_routes_are_recalled_by_place_and_marked_wrong(tmp_path):
    from afterlight.agent.routes import Routes
    r = Routes(tmp_path / "routes.json")
    r.add("systemsettings.exe", "turn on night light", ["click 'System'", "click 'Display'", "click 'Night light'"], True)
    assert "worked" in r.near("systemsettings.exe", "turn off the night light")[0]
    assert not r.near("shop.example", "turn off the night light") and not r.near("systemsettings.exe", "change my wallpaper")
    r.wrong()
    assert "did NOT work" in Routes(tmp_path / "routes.json").near("systemsettings.exe", "night light")[0]


def test_a_reloaded_page_is_not_reported_as_new():
    from afterlight.screen.perceive import Element, Snapshot, delta
    el = lambda i, n: Element(i, "link", n, (0, 0, 1, 1))
    page = lambda *e: Snapshot(1, "Tickets", "chrome.exe", (0, 0, 9, 9), list(e))
    old = page(el(1, "Open"), el(2, "Closed"))
    assert delta(old, page(el(3, "Open"), el(4, "Closed"))).startswith("Nothing new")
    d = delta(old, page(el(3, "Open"), el(4, "Closed"), el(5, "Charger")))
    assert d.startswith("+ 5 link 'Charger'") and "+ 3" not in d and "3 link 'Open'" in d


def test_the_list_says_what_is_so_now_and_where_you_are():
    from afterlight.screen.perceive import Element, Snapshot, render
    el = lambda i, r, n, v="": Element(i, r, n, (0, 0, 1, 1), v)
    out = render(Snapshot(1, "Mail", "chrome.exe", (0, 0, 9, 9), [el(1, "edit", "Address and search bar", "mail.example/in"), el(2, "link", "Inbox", "https://www.mail.example/in/"), el(3, "link", "Sent", "https://mail.example/sent"),
                                                                   el(4, "button", "Pause (k)"), el(5, "button", "Unmute"), el(6, "button", "Play"), el(7, "text", "Pause for thought")]))
    assert "[the page you are on]" in out.split("2 link")[1].split("\n")[0] and out.count("you are on") == 1
    assert "4 button 'Pause (k)' [playing now]" in out and "5 button 'Unmute' [muted now]" in out and out.count(" now]") == 2


def test_talk_key_tap_and_hold(monkeypatch):
    """A tap of Caps Lock stays ordinary Caps Lock; a hold talks, once, and Caps Lock is switched back before listening ends."""
    import time
    from afterlight.screen import takeover
    log = []
    monkeypatch.setattr(takeover, "tap", lambda vk: log.append(vk))
    monkeypatch.setattr(takeover.user32, "GetAsyncKeyState", lambda vk: 0x8000, raising=False)
    w = takeover.InputWatch(lambda k: log.append(k), lambda: None, log.append)
    w.HOLD = 0.05
    w._caps_down()
    w._caps_up.set()
    time.sleep(0.15)
    assert log == []
    for _ in range(4):  # the key repeats while held
        w._caps_down()
        time.sleep(0.04)
    w._caps_up.set()
    time.sleep(0.15)
    assert log == [True, 0x14, False]
