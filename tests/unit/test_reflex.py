"""Spoken phrases as speech-to-text writes them. A wrong instant action is much worse than a slow one."""
import pytest

from afterlight.agent import reflex
from afterlight.screen.perceive import Element, Snapshot


def el(i, role, name, **k):
    return Element(i, role, name, (0, 0, 20, 20), **k)


def screen(*extra):
    return Snapshot(1, "t", "chrome.exe", (0, 0, 1200, 800), [
        el(1, "edit", "Search", focused=True), el(2, "button", "Send"), el(3, "link", "Sign in"),
        el(4, "button", "Next page"), el(5, "button", "Save"), el(6, "button", "Save"), *extra])


def said(text, snap=None):
    """The instant result as one string: "cmd[ xN][ -> rest]", or None."""
    hit = reflex.match(text, screen() if snap is None else snap)
    if hit is None:
        return None
    cmds, rest = hit
    assert len({str(c) for c in cmds}) == 1
    out = str(cmds[0]) + (f" x{len(cmds)}" if len(cmds) > 1 else "")
    return out + (f" -> {rest}" if rest else "")


INSTANT = [
    ("Open Chrome.", "open Chrome"), ("open chrome", "open chrome"), ("Um, open Notepad.", "open Notepad"),
    ("Okay, open YouTube.", "open YouTube"), ("Can you please open Gmail?", "open Gmail"),
    ("Kindly open WhatsApp.", "open WhatsApp"), ("Just do one thing, open Calculator.", "open Calculator"),
    ("Please open the Chrome browser.", "open Chrome"), ("Open my calculator app.", "open calculator"),
    ("Go to youtube.com.", "open youtube.com"), ("Switch to VS Code.", "open VS Code"),
    ("Launch Spotify, please.", "open Spotify"), ("Open File Explorer.", "open File Explorer"),
    ("Open settings.", "open settings"), ("Chrome kholo.", "open Chrome"), ("Zara notepad khol do na.", "open notepad"),
    ("Bhai YouTube open karo yaar.", "open YouTube"), ("Chrome ko kholo.", "open Chrome"),
    ("Gmail open kar do.", "open Gmail"), ("क्रोम खोलो।", "open chrome"), ("यूट्यूब खोल दो।", "open youtube"),
    ("ज़रा व्हाट्सएप ओपन करो", "open whatsapp"), ("कैलकुलेटर खोलिए।", "open calculator"),
    ("YouTube kholo aur gaane chalao.", "open YouTube -> gaane chalao"),
    ("Open Gmail, then open the latest mail.", "open Gmail -> open the latest mail"),
    ("Scroll down.", "scroll down 5"), ("Scroll up a bit.", "scroll up 5"), ("Scroll down a little bit.", "scroll down 5"),
    ("Scroll down 3 times.", "scroll down 3"), ("Page down.", "scroll down 5"), ("Neeche scroll karo.", "scroll down 5"),
    ("Thoda upar jao.", "scroll up 5"), ("Scroll neeche karo.", "scroll down 5"), ("नीचे स्क्रॉल करो।", "scroll down 5"),
    ("थोड़ा ऊपर", "scroll up 5"),
    ("Go back.", "keys alt+left"), ("Peeche jao.", "keys alt+left"), ("वापस जाओ।", "keys alt+left"),
    ("Go forward.", "keys alt+right"), ("Open a new tab.", "keys ctrl+t"), ("नया टैब खोलो", "keys ctrl+t"),
    ("Close this tab.", "keys ctrl+w"), ("Close the tab only.", "keys ctrl+w"), ("Tab band karo.", "keys ctrl+w"),
    ("Close this window.", "keys alt+f4"), ("Ye window band kar do.", "keys alt+f4"), ("Isko band karo.", "keys alt+f4"),
    ("Undo that.", "keys ctrl+z"), ("Redo.", "keys ctrl+y"), ("Copy this.", "keys ctrl+c"), ("कॉपी करो", "keys ctrl+c"),
    ("Paste karo.", "keys ctrl+v"), ("Select all.", "keys ctrl+a"), ("Sab select karo.", "keys ctrl+a"),
    ("Save the file.", "keys ctrl+s"), ("सेव करो।", "keys ctrl+s"), ("Refresh the page.", "keys f5"),
    ("Press Enter.", "keys enter"), ("Enter dabao.", "keys enter"), ("Press escape.", "keys esc"),
    ("Show the desktop.", "keys win+d"), ("Mute karo.", "keys mute"), ("Pause the video.", "keys playpause"),
    ("Next song.", "keys nexttrack"), ("Volume up.", "keys volumeup x5"), ("Awaaz kam karo.", "keys volumedown x5"),
    ("आवाज़ बढ़ाओ", "keys volumeup x5"),
    ("Click Send.", "click 2"), ("Click on the sign in link.", "click 3"), ("Send button dabao.", "click 2"),
    ("Tap on next.", "click 4"),
    ("Type hello world.", "type 0 hello world"), ("Namaste likho.", "type 0 Namaste"),
]

# Every one of these needs the model.
NEAR_MISS = [
    "Don't close this window.", "Do not close this tab.", "Window band mat karo.", "Tab band nahi karna.",
    "इसे बंद मत करो", "How do I close this tab?", "Why did you close this window?", "Close it.", "Band karo.",
    "Close the popup.", "Close all the tabs.", "Close this tab and open Gmail.",
    "Open the email from Rahul.", "Open the first result.", "Open that file.", "Open the settings menu in this app.",
    "Open Rahul's chat.", "Open my resume.", "Open a new document and write my name.", "Don't open Chrome.",
    "Chrome mat kholo.", "Open Chrome, no, open Edge.", "Open Chrome or Edge.", "Go to the next page.",
    "Go to the bottom.", "Show me the price.", "Start recording.", "Switch to dark mode.",
    "Rahul wala message kholo.", "Scroll down and tell me the price.", "Scroll down till you find the address.",
    "Scroll down to the comments.", "Don't scroll down.", "Go back and delete it.", "Back up my files.",
    "Save the money transfer details.", "Save this as report.", "Copy the link and send it to Priya.",
    "Paste it in WhatsApp.", "Select all the unread emails.", "Play Arijit Singh songs.", "Pause the download.",
    "Mute the group on WhatsApp.", "Undo the last payment.", "Press enter after checking the amount.",
    "Type a letter to my manager.", "Write an email to HR about leave.", "Write to Rahul that I am late.",
    "Type the address from this page.", "Write down what you see.", "Manager ko ek letter likho.",
    "मेरा नाम लिखो", "Click the second one.", "Click on it.", "Click here.", "Click the next one.",
    "Click save.",  # two controls called Save
    "Click delete my account.", "Click send and close the window.", "Don't click send.",
    "What is on the screen?", "Delete this file.", "Send the message.",
]


@pytest.mark.parametrize("text,want", INSTANT)
def test_instant(text, want):
    assert said(text) == want


@pytest.mark.parametrize("text", NEAR_MISS)
def test_goes_to_model(text):
    assert said(text) is None


def test_in_app_name_beats_app():
    s = screen(el(9, "button", "Settings"))
    assert said("Open settings.", s) is None
    assert said("Open Chrome.", s) == "open Chrome"


@pytest.mark.parametrize("field", [el(1, "edit", "Message"), el(1, "edit", "Message", focused=True, value="draft"),
                                   el(1, "button", "Go", focused=True)])
def test_type_needs_an_empty_focused_field(field):
    assert said("type hello", Snapshot(1, "t", "a.exe", (0, 0, 9, 9), [field])) is None


def test_without_a_screen():
    assert reflex.match("click send") is None
    assert reflex.match("type hello") is None
    assert reflex.match("scroll down") is not None


@pytest.mark.parametrize("text", ["Stop.", "Um, stop.", "Cancel that.", "Ruk jao.", "बस।", "Never mind."])
def test_stop(text):
    assert reflex.is_stop(text)


@pytest.mark.parametrize("text", ["Stop the video.", "Don't stop.", "Cancel my subscription.", "Bus ticket book karo."])
def test_not_stop(text):
    assert not reflex.is_stop(text)


@pytest.mark.parametrize("text,want", [
    ("Yes.", True), ("Okay.", True), ("Haan ji.", True), ("हाँ", True), ("No.", False), ("Nahi.", False),
    ("मत करो", False), ("Yes, but not that one.", None), ("No problem, go ahead.", None), ("What?", None)])
def test_yes_no(text, want):
    assert reflex.yes_no(text) is want


def test_side_by_side_and_tiling():
    from afterlight.agent import reflex
    assert reflex.match("Keep Chrome and Notepad side by side.")[0][0].options == ["Chrome", "Notepad"]
    assert len(reflex.match("put chrome, notepad, paint and calculator in four corners")[0][0].options) == 4
    assert reflex.match("arrange my windows")[0][0].op == "tile"
    assert reflex.match("restore the windows")[0][0].op == "untile"
    assert reflex.match("put the two invoices side by side") is None


def test_installed_app_names_open_instantly():
    from afterlight.agent import reflex
    assert reflex.match("open Blender", None, {"blender": 1})[0][0].text == "Blender"
    assert reflex.match("open Blender") is None


def browser(url):
    return Snapshot(1, "Page - Google Chrome", "chrome.exe", (0, 0, 800, 600), [Element(1, "edit", "Address and search bar", (0, 0, 9, 9), url)])


@pytest.mark.parametrize("text, url, goes_to, query, rest, first", [
    ("Search MKBHD in YT", "", "youtube", "MKBHD", "", False),
    ("search for M K B H D on you tube", "", "youtube", "MKBHD", "", False),
    ("Search for lofi music", "youtube.com/watch?v=1", "youtube", "lofi music", "", False),
    ("Search for lofi music on YouTube and play the first video", "", "youtube", "lofi music", "", True),
    ("Play Kesariya on YouTube", "", "youtube", "Kesariya", "", True),
    ("Open Chrome and search for cricket score", "", "google", "cricket score", "", False),
    ("Search wireless headphones on Amazon", "", "amazon", "wireless headphones", "", False),
    ("Search for Mount Everest and tell me how tall it is", "en.wikipedia.org/wiki/Main_Page", "wikipedia", "Mount Everest", "tell me how tall it is", False),
])
def test_searches_go_to_the_site_that_was_meant(text, url, goes_to, query, rest, first):
    cmds, left = reflex.match(reflex.tidy(text), browser(url) if url else screen())
    assert cmds[0].options[:2] == [goes_to, query] and left == rest and (len(cmds) == 2) == first


@pytest.mark.parametrize("text", ["search for the invoice from Rahul", "find the save button", "search my mail for tickets", "find this file"])
def test_searches_inside_an_app_are_left_to_the_model(text):
    assert reflex.match(text, screen()) is None
    assert reflex.match(text, browser("mail.google.com/mail/u/0")) is None


@pytest.mark.parametrize("text", ["Open Chrome and start YT", "Open Chrome and start YouTube.", "open chrome and go to you tube"])
def test_a_site_in_a_browser_is_one_step(text):
    cmds, rest = reflex.match(reflex.tidy(text), screen())
    assert len(cmds) == 1 and cmds[0].op == "open" and cmds[0].text.lower() == "youtube" and cmds[0].options[2] == "google chrome" and not rest


def tabs():
    return Snapshot(1, "YouTube", "chrome.exe", (0, 0, 800, 600), [el(1, "tab", "YouTube", state="selected"), el(2, "tab", "Inbox (4) - Gmail"),
                                                                    el(3, "tab", "Raj - LinkedIn"), el(4, "tab", "Akash - LinkedIn")])


@pytest.mark.parametrize("text, op, i", [("Switch to the Gmail tab", "click", 2), ("Close the Gmail tab.", "closetab", 2), ("go back to the YT tab", "click", 1),
                                         ("open my raj tab", "click", 3)])
def test_a_tab_is_found_by_its_name(text, op, i):
    cmds, rest = reflex.match(reflex.tidy(text), tabs())
    assert (cmds[0].op, cmds[0].id, rest) == (op, i, "")


def test_two_tabs_that_fit_are_not_guessed_between():
    assert reflex.match("close the LinkedIn tab", tabs()) is None
    assert reflex.match("close the other tabs", tabs())[0][0].text == "others"
    assert reflex.match("next tab", tabs())[0][0].text == "ctrl+tab"
