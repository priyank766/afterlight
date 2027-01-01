"""The gate every action passes through, in code. The model cannot talk its way past it.

allow   -> run now
confirm -> show a card; no answer means NO
deny    -> never run

Everything on screen is untrusted: a web page can try to instruct the model. So the gate judges the
live control and the resolved target, never the model's description of them.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlsplit

from ..screen.apps import SITE_NAMES
from ..screen.perceive import EDITABLE, Element, Snapshot, words
from .protocol import Cmd

# Risky wherever the word appears in a label.
ANYWHERE = re.compile(
    r"\b(delet(?:e|es|ing)|eras(?:e|es|ing)|trash|recycle bin|(?:move|send) to bin|discard|pay|payments?|buy|purchase|"
    r"checkout|check out|donate|withdraw|transfer|place (?:your )?order|order now|submit|publish|uninstall|don'?t save|"
    r"sign out|log ?out|shut ?down|factory|unsubscribe|deactivate|authori[sz]e|sends?|sending|remov(?:e|es|ing)|install|"
    r"confirm|wipe|cancel (?:subscription|plan|membership|account)|close account|i agree|always allow|bhejo|hatao)\b"
    r"|भेज|हटा|मिटा|भुगतान|खरीद|डिलीट|पेमेंट|सेंड", re.I)
# Risky only as the label's verb, so "Share price", "Call history" and "Sort order" stay free.
STARTS = re.compile(
    r"^\W*(post|share|join|leave|call|video call|start call|tweet|reply all|subscribe|accept|agree|allow|grant|approve|"
    r"restart|reset|format disk|overwrite|replace|merge|deploy|push|invite|block|report|sign|apply|run|enable|"
    r"register|sign up|book|reserve|request (?:a |an |your )?(?:visit|appointment|call ?back|quote|ride|booking|service|refund|access|demo|pick-?up)|rsvp|enrol|disable|turn off|upload|save changes|clear)\b"
    r"(?! (?:price|history|settings|menu|options|with\.\.\.|quote|formatting|search|marks?|reader)(?!\w))", re.I)
AFFIRM = re.compile(r"^\W*(yes|ok|okay|continue|proceed|next|finish|haan|हाँ|हां)\W*$", re.I)
WARNING = re.compile(r"are you sure|cannot be undone|can'?t be undone|permanent|will be lost|irreversible", re.I)
COMPOSE = re.compile(r"message|reply|comment|compose|write|post|tweet|body|chat|संदेश", re.I)
MONEY = re.compile(r"\b(transfer|payment|pay|checkout|cvv|card number|upi|beneficiary|billing)\b", re.I)
SEARCHY = re.compile(r"\bsearch|\bfind\b|\bfilter|\burl\b|omnibox|खोज", re.I)
TERMINAL_UI = re.compile(r"\bterminal\b|command prompt|powershell|\bconsole\b", re.I)
CARD = re.compile(r"(?<!\d)(?:\d[\s.\-\u2010-\u2015]?){12,18}\d(?!\d)")
PROGRAM = re.compile(r"\.(exe|bat|cmd|ps1|msi|msix|vbs|js|lnk|reg|scr|com|jar|hta|wsf|py)\s*$", re.I)

CHAT_APPS = {"whatsapp.exe", "whatsapp.root.exe", "slack.exe", "ms-teams.exe", "teams.exe", "telegram.exe",
             "discord.exe", "olk.exe", "outlook.exe", "signal.exe", "claude.exe", "chatgpt.exe"}
TERMINALS = {"windowsterminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe", "wt.exe",
             "openconsole.exe", "mintty.exe", "wsl.exe", "alacritty.exe", "wezterm-gui.exe", "conemu64.exe",
             "conemu.exe", "tabby.exe", "putty.exe", "bash.exe", "ubuntu.exe", "warp.exe", "hyper.exe", "kitty.exe"}
ADMIN = {"regedit.exe", "mmc.exe", "taskmgr.exe"}
BLOCKED = {"1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe", "dashlane.exe", "lastpass.exe",
           "protonpass.exe", "enpass.exe", "nordpass.exe",
           "consent.exe", "credentialuibroker.exe", "lockapp.exe", "logonui.exe", "securityhealthui.exe"}
SHELL_NAME = re.compile(r"terminal|powershell|command prompt|\bcmd\b|\bwsl\b|ubuntu|debian|git (bash|cmd|gui)|registry|"
                        r"\bsh\b|\bbash\b|\bpwsh\b|anaconda|native tools|msys|\bkali\b|putty|alacritty|wezterm|\bidle\b|^run$|computer management|task scheduler|group policy|recovery", re.I)

# Key combos that cannot send, delete or run anything. Everything else asks.
SAFE_KEYS = {frozenset(k.split("+")) for k in (
    "ctrl+c ctrl+v ctrl+x ctrl+a ctrl+z ctrl+y ctrl+s ctrl+f ctrl+l ctrl+t ctrl+n ctrl+k ctrl+b ctrl+i ctrl+u ctrl+e "
    "ctrl+tab ctrl+shift+tab ctrl+shift+n ctrl+home ctrl+end ctrl+left ctrl+right ctrl+up ctrl+down ctrl+shift+t ctrl+0 ctrl+= ctrl+- "
    "ctrl+1 ctrl+2 ctrl+3 ctrl+4 ctrl+5 ctrl+6 ctrl+7 ctrl+8 ctrl+9 ctrl+r ctrl+shift+left ctrl+shift+right "
    "shift+left shift+right shift+up shift+down shift+home shift+end shift+tab alt+left alt+right alt+up alt+tab "
    "f2 win+d win+e win+i win+left win+right win+up win+down esc escape tab up down left right home end pageup pagedown "
    "f3 f5 f6 f11 volumeup volumedown mute playpause nexttrack prevtrack").split()}
CONSENT = re.compile(r"agree|accept|terms|consent|authori|allow|enable|disable|share|delete|erase|pay|always|turn o", re.I)
CLOSES = {frozenset({"alt", "f4"}), frozenset({"ctrl", "w"})}
CLOSE_SAID = re.compile(r"\b(close|quit|exit|band kar\w*|band)\b|बंद", re.I)
ACTIVATES = {frozenset({"enter"}), frozenset({"space"})}


@dataclass(frozen=True)
class Verdict:
    level: str  # allow | confirm | deny
    reason: str = ""


ALLOW = Verdict("allow")
PASSIVE = {"plan", "need", "read", "shot", "wait", "point", "look", "see", "ask", "next", "done", "scroll"}


def plain(label: str) -> str:
    """The label as a person reads it: no invisible characters, full-width letters or underscores."""
    t = unicodedata.normalize("NFKC", label)
    return "".join(c for c in t if unicodedata.category(c) not in ("Cf", "Co")).replace("_", " ").strip()


def disguised(label: str) -> bool:
    """Latin mixed with Cyrillic or Greek inside one word: a look-alike, not a language."""
    for word in re.findall(r"\w+", label):
        kinds = {unicodedata.name(c, "?").split()[0] for c in word if c.isalpha()}
        if "LATIN" in kinds and kinds & {"CYRILLIC", "GREEK"}:
            return True
    return False


def unlabelled(label: str) -> bool:
    return not re.search(r"\w", plain(label))


def label_risk(label: str, snap: Snapshot | None) -> bool:
    t = plain(label)
    if disguised(label) or ANYWHERE.search(t) or STARTS.search(t):
        return True
    return bool(AFFIRM.match(t)) and snap is not None and _dialogish(snap)


def _dialogish(snap: Snapshot) -> bool:
    """A small window, or one whose own text mentions something risky."""
    w, h = snap.rect[2] - snap.rect[0], snap.rect[3] - snap.rect[1]
    text = plain(" ".join([snap.title] + [e.name for e in snap.elements if e.role in ("text", "ocr")]))
    return (w < 900 and h < 600) or bool(ANYWHERE.search(text) or WARNING.search(text))


def check(cmd: Cmd, el: Element | None, snap: Snapshot | None, said: str = "", ask_every: bool = False) -> Verdict:
    """`el` is the live control the action will hit: for keys, the control that has focus right now."""
    if cmd.op in PASSIVE:
        return ALLOW
    v = _check(cmd, el, snap, said)
    return Verdict("confirm", f"{cmd}?") if ask_every and v.level == "allow" else v


def _check(cmd: Cmd, el: Element | None, snap: Snapshot | None, said: str) -> Verdict:
    app = snap.app if snap else ""
    if cmd.op == "open":
        return Verdict("deny", "Use check_open with the resolved target")
    if app in BLOCKED:
        return Verdict("deny", "I don't operate password managers or security prompts")
    name = el.name if el else ""

    if cmd.op == "type":
        if el is None:
            return Verdict("deny", "No text field to type into")
        if el.role not in EDITABLE:  # putting the cursor there would press it
            return Verdict("deny", f"{el.id} is a {el.role}, not a text field; use click {el.id} to press it")
        if el.password:
            return Verdict("deny", "Please type the password yourself")
        if CARD.search(cmd.text):
            return Verdict("deny", "Please enter card or account numbers yourself")
        if re.search(r"[\r\n]", cmd.text):
            return Verdict("confirm", "Type several lines? In some apps a new line sends or runs the text.")
        if app in ADMIN:
            return Verdict("confirm", f"Type “{cmd.text[:60]}” in {app.removesuffix('.exe')}?")
        if len(el.value) > 40 and not SEARCHY.search(name):
            return Verdict("confirm", f"Replace the existing text in “{name[:40] or 'this field'}”?")
        return ALLOW

    if cmd.op in ("click", "double", "right"):
        if el is None:
            return Verdict("deny", "That control is not on screen")
        if el.role == "seen":  # found by looking at pixels: the name is the model's guess, not a real label
            asked = words(name) and words(name) <= words(said)  # but it is exactly what the user told us to click
            if not asked or not words(el.value) <= words(said) or label_risk(f"{name} {el.value}", snap) or label_risk(el.value, snap) or re.search(r"\b(bin|cross|x)\b", name, re.I):
                return Verdict("confirm", f"Click “{el.value[:60]}”?" if el.value not in ("", "unreadable") else "Click here?")
            return ALLOW
        if app in TERMINALS and cmd.op == "right":
            return Verdict("confirm", "Right-click in the terminal? It may paste and run.")
        if app == "explorer.exe" and cmd.op != "right" and PROGRAM.search(name):
            return Verdict("confirm", f"Run “{name[:60]}”?")
        if cmd.op == "right":
            return ALLOW
        if app in ADMIN or unlabelled(name) and el.role not in EDITABLE:
            return Verdict("confirm", f"Click “{name[:60] or 'an unlabelled ' + el.role}”?")
        named = words(name) and words(name) <= words(said) and not re.search(r"agree|accept|terms|consent|authori|allow|delete|erase|disable|share", name, re.I)
        if el.role in ("checkbox", "radio") and (named or not CONSENT.search(name)):  # "mark Pay rent as done" pays nothing
            return ALLOW  # ticking "Send me the newsletter" sends nothing, and can be unticked
        if el.role not in EDITABLE and label_risk(name, snap):
            return Verdict("confirm", f"Click “{name[:60]}”?")
        return ALLOW

    if cmd.op == "keys":
        combo = frozenset(cmd.text.lower().replace(" ", "").split("+"))
        if combo == {"ctrl", "v"} and (app in TERMINALS or TERMINAL_UI.search(name)):
            return Verdict("confirm", "Paste into the terminal? It may run at once.")
        if combo in SAFE_KEYS:
            return ALLOW
        if combo in CLOSES and CLOSE_SAID.search(said) and app not in TERMINALS and (
                "w" in combo or not re.search(r"\btabs?\b|टैब", said, re.I)):
            return ALLOW  # the user said to close it, and apps ask about unsaved work themselves
        if combo in ACTIVATES:
            where = f"{name} {snap.title if snap else ''}"
            if app in TERMINALS or TERMINAL_UI.search(name):
                return Verdict("confirm", f"Run this command: {(el.value if el else '')[-80:] or 'the typed line'}?")
            if el is None:
                return Verdict("confirm", f"Press {cmd.text}? I can't tell what has focus.")
            if app == "explorer.exe" and re.search(r"address", name, re.I) or re.match(r"run$", snap.title if snap else "", re.I):
                return Verdict("confirm", f"Open “{el.value[:80]}”?")
            if PROGRAM.search(name):
                return Verdict("confirm", f"Run “{name[:60]}”?")
            if SEARCHY.search(name) and el.role in EDITABLE:
                return ALLOW
            page = " ".join([snap.title] + [e.name for e in snap.elements if e.role in ("text", "ocr")]) if snap else ""
            if el.role in EDITABLE and (app in CHAT_APPS or COMPOSE.search(where) or MONEY.search(page) or re.search(r"e-?mail|phone|cvv", name, re.I)):
                return Verdict("confirm", "Press Enter? This may send or submit it.")
            if el.role not in EDITABLE and (unlabelled(name) or label_risk(name, snap)):
                return Verdict("confirm", f"Press {cmd.text} on “{name[:60] or 'this'}”?")
            return ALLOW
        return Verdict("confirm", f"Press {cmd.text}?")
    return Verdict("confirm", f"{cmd}?")


def check_open(kind: str, target: str, said: str) -> Verdict:
    """kind is 'app' (target = its real installed name) or 'url'. `said` is what the user actually spoke."""
    if kind == "app":
        return Verdict("confirm", f"Open {target}?") if SHELL_NAME.search(target) else ALLOW
    try:
        u = urlsplit(target)
        host = (u.hostname or "").removeprefix("www.")
    except ValueError:
        return Verdict("deny", "That address is malformed")
    if u.scheme not in ("http", "https") or not host:
        return Verdict("deny", "I only open installed apps and websites")
    # Free only when the user spoke this very site: a page could tell the model to leak what is on screen
    # through a link. The registered name must equal a spoken word, and nothing may be attached to it.
    parts = host.split(".")
    two = len(parts) > 2 and parts[-2] in ("co", "com", "org", "gov", "ac", "net")
    name, sub = parts[-3 if two else -2] if len(parts) > 1 else host, parts[: -3 if two else -2]
    heard = set(re.findall(r"[a-z0-9-]+", said.lower())) | {re.sub(r"\W", "", said.lower().split("open", 1)[-1])}
    heard |= {full for short, full in SITE_NAMES.items() if re.search(rf"\b{re.escape(short)}\b", said, re.I)}  # "yt" is YouTube
    spoken = name in heard and not sub or host == "mail.google.com" and "gmail" in heard
    if spoken and host.isascii() and not u.username and u.path in ("", "/") and not u.query and not u.fragment and "\\" not in target:
        return ALLOW
    shown = host if len(host) < 60 else "…" + host[-58:]
    return Verdict("confirm", f"Open the website {shown}?")
