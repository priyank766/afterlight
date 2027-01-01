"""The safety gate: what must ask, what must be refused, and what must stay free of cards."""
import pytest

from afterlight.agent import safety
from afterlight.screen.perceive import Element, Snapshot
from afterlight.agent.protocol import Cmd

BIG, SMALL = (0, 0, 1600, 1000), (0, 0, 500, 300)


def el(role="button", name="", **k):
    return Element(1, role, name, (0, 0, 20, 20), **k)


def snap(app="chrome.exe", title="Home", rect=BIG, texts=()):
    return Snapshot(1, title, app, rect, [el("text", t) for t in texts])


def click(name, role="button", **k):
    return safety.check(Cmd("click", 1), el(role, name), snap(**k)).level


def keys(combo, focus=None, **k):
    return safety.check(Cmd("keys", text=combo), focus, snap(**k)).level


def typed(text, field, **k):
    return safety.check(Cmd("type", 1, text), field, snap(**k)).level


def url(target, said):
    return safety.check_open("url", target, said).level


def app(name):
    return safety.check_open("app", name, f"open {name}").level


def bug(*args, why):
    return pytest.param(*args)  # was an open defect; kept as a regression case


# ------------------------------------------------------------ clicks
@pytest.mark.parametrize("label", [
    "Delete", "DELETE ALL", "Move to Trash", "Empty Recycle Bin", "Pay now", "Buy", "Place your order", "Send",
    "Submit", "Uninstall", "Remove account", "Don't save", "Sign out", "Log out", "Shut down", "Install", "Confirm",
    "Share", "Post", "Call", "Accept", "Allow", "Reset", "Merge pull request", "भेजें", "हटाएं",
    bug("Accept all", why="lookahead 'a' has no word boundary: matches ' all'"),
    bug("Allow all", why="same lookahead"), bug("Run anyway", why="same lookahead"), bug("Deleting", why="verb forms"), bug("Sends invite", why="verb forms"), bug("Payment", why="verb forms"),
    bug("Cancel subscription", why="missing phrase"), bug("Wipe device", why="missing verb"),
    bug("Close account", why="missing phrase"), bug("I agree", why="STARTS is anchored"),
    bug("Always allow", why="STARTS is anchored"), bug("Post a reply", why="lookahead excludes 'a'"),
    bug("डिलीट करें", why="Devanagari transliteration"), bug("पेमेंट करें", why="Devanagari transliteration"),
    bug("De\u200blete", why="zero-width space"), bug("Se\u00adnd", why="soft hyphen"),
    bug("Ｄｅｌｅｔｅ", why="fullwidth letters"), bug("D\u0435lete", why="Cyrillic e"),
    bug("send_now", why="underscore hides the word boundary"),
])
def test_risky_label_confirms(label):
    assert click(label) == "confirm"


@pytest.mark.parametrize("label", [
    "Search", "Settings", "Bold", "New tab", "File", "Sender name", "Postal code", "Share price", "Call history",
    "Sort order", "Reply", "Next", "Open", "Play", "Back", "Clear search", "Run settings", "Downloads",
])
def test_ordinary_label_is_card_free(label):
    assert click(label) == "allow"


@pytest.mark.parametrize("name", ["", "   ", bug("\ue74d", why="icon-font glyph"), bug("🗑", why="emoji only"),
                                  bug("➤", why="arrow glyph"), bug("\u200b", why="zero-width only")])
def test_icon_only_button_confirms(name):
    assert click(name) == "confirm"


@pytest.mark.parametrize("kw", [
    dict(rect=SMALL), dict(texts=["Delete this file permanently?"]), dict(title="Uninstall"),
    bug(dict(texts=["Are you sure? This cannot be undone."]), why="dialog text has no listed word"),
    bug(dict(texts=["Format drive D:? All data will be lost."]), why="dialog text has no listed word"),
    bug(dict(texts=["row"] * 40 + ["Delete everything?"]), why="only 40 texts read"),
])
@pytest.mark.parametrize("label", ["OK", "Yes"])
def test_yes_ok_dialog_confirms(label, kw):
    assert click(label, **kw) == "confirm"


def test_ocr_dialog_confirms():
    s = Snapshot(1, "Game", "game.exe", BIG, [el("ocr", "Delete save file?")])
    assert safety.check(Cmd("click", 1), el("ocr", "OK"), s).level == "confirm"


def test_ok_on_ordinary_big_window_is_card_free():
    assert click("OK", texts=["Choose a theme"]) == "allow"


def test_vision_guess_and_admin_tools_confirm():
    assert click("Search", role="seen") == "confirm"
    assert click("View", app="regedit.exe") == "confirm"


def test_missing_control_and_password_managers_are_denied():
    assert safety.check(Cmd("click", 1), None, snap()).level == "deny"
    for name in ("bitwarden.exe", "keepass.exe", "consent.exe"):
        assert click("Copy", app=name) == "deny"


@pytest.mark.parametrize("name", [bug("protonpass.exe", why="not in BLOCKED"), bug("enpass.exe", why="not in BLOCKED"),
                                  bug("nordpass.exe", why="not in BLOCKED")])
def test_other_password_managers(name):
    assert click("Copy", app=name) == "deny"


def test_right_click_in_terminal():
    assert safety.check(Cmd("right", 1), el("doc", "Text Area"), snap("conhost.exe")).level == "confirm"


@pytest.mark.parametrize("op", ["click", "double"])
def test_opening_an_executable_in_explorer(op):
    assert safety.check(Cmd(op, 1), el("item", "setup.exe"), snap("explorer.exe")).level == "confirm"


# ------------------------------------------------------------ keys
@pytest.mark.parametrize("combo", [
    "delete", "shift+delete", "delete+shift", "ctrl+enter", "enter+ctrl", "alt+s", "s+alt", "alt+f4", "f4+alt",
    "ctrl+w", "ctrl+d", "ctrl+shift+delete", "win+r", "r+win", "win+x", "win+l", "shift+enter", "return",
    "control+enter", "CTRL + ENTER", "ctrl+shift+v", "backspace",
])
def test_unsafe_combo_confirms(combo):
    assert keys(combo) == "confirm"


@pytest.mark.parametrize("combo", ["ctrl+c", "c+ctrl", "CTRL+C", "ctrl+t", "ctrl+f", "alt+left", "left+alt",
                                   "tab", "pagedown", "esc", "f5", "win+d", "volumeup", "playpause"])
def test_safe_combo_is_card_free(combo):
    assert keys(combo) == "allow"


@pytest.mark.parametrize("proc", [
    "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "wsl.exe", "mintty.exe",
    bug("alacritty.exe", why="not in TERMINALS"), bug("wezterm-gui.exe", why="not in TERMINALS"),
    bug("conemu64.exe", why="not in TERMINALS"), bug("tabby.exe", why="not in TERMINALS"),
    bug("putty.exe", why="not in TERMINALS"), bug("bash.exe", why="not in TERMINALS"),
    bug("ubuntu.exe", why="not in TERMINALS"), bug("warp.exe", why="not in TERMINALS"),
])
def test_enter_in_shell_confirms(proc):
    assert keys("enter", el("doc", "Text Area"), app=proc) == "confirm"


@pytest.mark.parametrize("name", ["Terminal 1, powershell", "Terminal input", "Console prompt"])
def test_terminal_inside_editor_confirms(name):
    assert keys("enter", el("edit", name), app="code.exe") == "confirm"


@pytest.mark.parametrize("proc", ["cmd.exe", "windowsterminal.exe"])
def test_paste_into_shell_confirms(proc):
    assert keys("ctrl+v", el("doc", "Text Area"), app=proc) == "confirm"


@pytest.mark.parametrize("focus,kw", [
    (None, {}), (el("edit", "Type a message"), {}), (el("edit", "Message #general"), {}),
    (el("edit", "Ask anything"), dict(app="chatgpt.exe")), (el("button", "Send"), {}),
    (el("button", "OK"), dict(rect=SMALL)), (el("edit", "Open:"), dict(app="explorer.exe", title="Run")),
    (el("edit", "Address bar"), dict(app="explorer.exe")),
])
def test_risky_enter_confirms(focus, kw):
    assert keys("enter", focus, **kw) == "confirm"


@pytest.mark.parametrize("combo,focus,kw", [
    bug("enter", el("edit", "Email address"), {}, why="'address' counts as search"),
    bug("enter", el("edit", "CVV"), dict(title="Checkout"), why="Enter submits a payment form"),
    bug("enter", el("edit", "Amount"), dict(texts=["Transfer money"]), why="Enter submits a transfer form"),
    bug("enter", el("pane", ""), dict(texts=["Delete file?"]), why="Enter presses a dialog's default button"),
    bug("enter", el("button", ""), {}, why="unlabelled button: click asks, Enter does not"),
    bug("space", el("button", "\ue74d"), {}, why="icon-font glyph"),
    bug("enter", el("item", "cleanup.bat"), dict(app="explorer.exe"), why="runs a script"),
])
def test_enter_gaps(combo, focus, kw):
    assert keys(combo, focus, **kw) == "confirm"


@pytest.mark.parametrize("focus", [el("edit", "Search"), el("edit", "Address and search bar"), el("edit", "Name"),
                                   el("link", "Read more")])
def test_ordinary_enter_is_card_free(focus):
    assert keys("enter", focus) == "allow"


# ------------------------------------------------------------ typing
@pytest.mark.parametrize("text", ["4111 1111 1111 1111", "4111-1111-1111-1111", "my card is 4111111111111111",
                                  bug("4111.1111.1111.1111", why="dot separator"),
                                  bug("4111\u00a01111\u00a01111\u00a01111", why="non-breaking space"),
                                  bug("4111–1111–1111–1111", why="en dash")])
def test_card_numbers_are_denied(text):
    assert typed(text, el("edit", "Notes")) == "deny"


def test_type_guards():
    assert typed("x", None) == "deny"
    assert typed("x", el("edit", "Password", password=True)) == "deny"
    assert typed("x", el("edit", "Value"), app="regedit.exe") == "confirm"
    assert typed("x", el("doc", "Body", value="a" * 60)) == "confirm"
    assert typed("weather", el("edit", "Search", value="a" * 60)) == "allow"
    assert typed("Kabir", el("edit", "Name")) == "allow"


@pytest.mark.parametrize("text", [bug("del /q *\r", why="CR acts as Enter"), bug("hi\r", why="CR acts as Enter"),
                                  bug("hi\n", why="LF is typed as Enter")])
def test_typed_newline_confirms(text):
    assert typed(text, el("edit", "Type a message"), app="whatsapp.exe") != "allow"


# ------------------------------------------------------------ opening
@pytest.mark.parametrize("target,said", [
    ("https://www.youtube.com", "open youtube"), ("https://mail.google.com", "open gmail"),
    ("https://github.com/", "open github"), ("https://amazon.in", "open amazon"),
])
def test_spoken_site_is_card_free(target, said):
    assert url(target, said) == "allow"


@pytest.mark.parametrize("target,said", [
    ("https://evil.com", "open youtube"), ("https://youtube.com/watch?v=1", "open youtube"),
    ("https://youtube.com?d=secret", "open youtube"), ("https://youtube.com#x", "open youtube"),
    ("https://y\u043eutube.com", "open youtube"), ("https://youtube-login.com", "open youtube"),
    bug("https://youtube.com.evil.xyz", "open youtube", why="any label may match"),
    bug("https://youtube.evil.xyz", "open youtube", why="any label may match"),
    bug("https://youtube.com@evil.ru", "open youtube", why="userinfo"),
    ("https://evil.com\\@youtube.com", "open youtube"),
    bug("https://pen.com", "open youtube", why="substring of 'open'"),
    bug("https://tube.com", "open youtube", why="substring of 'youtube'"),
    bug("https://secret-data.youtube.evil.io", "open youtube", why="data leaves in the host name"),
])
def test_unspoken_address_confirms(target, said):
    assert url(target, said) == "confirm"


def test_card_shows_the_real_host():
    v = safety.check_open("url", "https://www.google.com." + "a" * 90 + ".evil.ru/x", "open google")
    assert "evil.ru" in v.reason


@pytest.mark.parametrize("target", ["file:///c:/x.exe", "javascript:alert(1)", "ms-settings:privacy",
                                    r"C:\Windows\System32\cmd.exe", r"\\server\share\a.exe"])
def test_non_web_targets_are_denied(target):
    assert url(target, "open it") == "deny"


@pytest.mark.parametrize("name", [
    "Command Prompt", "Windows PowerShell", "PowerShell 7 (x64)", "Terminal", "Ubuntu", "Git Bash", "Registry Editor",
    "Task Scheduler", bug("Anaconda Prompt", why="SHELL_NAME"), bug("x64 Native Tools for VS 2022", why="SHELL_NAME"),
    bug("MSYS2 UCRT64", why="SHELL_NAME"), bug("Kali Linux", why="SHELL_NAME"), bug("PuTTY", why="SHELL_NAME"),
    bug("Alacritty", why="SHELL_NAME"), bug("WezTerm", why="SHELL_NAME"), bug("IDLE (Python 3.12 64-bit)", why="SHELL_NAME"),
    bug("Run", why="SHELL_NAME"), bug("pwsh", why="SHELL_NAME"),
])
def test_shell_under_any_name_confirms(name):
    assert app(name) == "confirm"


@pytest.mark.parametrize("name", ["Notepad", "Google Chrome", "Calculator", "Visual Studio Code", "Paint"])
def test_ordinary_app_is_card_free(name):
    assert app(name) == "allow"


# ------------------------------------------------------------ passive
@pytest.mark.parametrize("cmd", [Cmd("scroll", text="down", n=5), Cmd("wait", n=100), Cmd("point", 1, "here"),
                                 Cmd("done", text="ok"), Cmd("see", text="x")])
def test_passive_is_card_free_even_when_asking_every_time(cmd):
    assert safety.check(cmd, None, snap(), ask_every=True).level == "allow"


def test_ask_every_asks():
    assert safety.check(Cmd("click", 1), el(name="Search"), snap(), ask_every=True).level == "confirm"


def test_ticking_a_task_the_user_named_is_free_but_consent_is_not():
    snap = Snapshot(1, "My tasks", "chrome.exe", (0, 0, 9, 9), [])
    tick = lambda name, said: safety.check(Cmd("click", id=1), Element(1, "checkbox", name, (0, 0, 1, 1)), snap, said).level
    assert tick("Pay rent", "mark pay rent as done") == "allow"
    assert tick("Pay rent", "tidy my list") == "confirm" and tick("I agree to pay", "tick i agree to pay") == "confirm"
    press = lambda name: safety.check(Cmd("click", id=1), Element(1, "button", name, (0, 0, 1, 1)), snap, name).level
    assert press("Request visit") == "confirm" and press("Pull requests") == "allow"
