"""Open or switch to an app by its spoken name, with no model involved."""
from __future__ import annotations

import difflib
import os
import re
import subprocess
import time
from urllib.parse import quote_plus, urlsplit

from . import win32

ALIASES = {"browser": "google chrome", "chrome": "google chrome", "vs code": "visual studio code",
           "code": "visual studio code", "vscode": "visual studio code", "explorer": "file explorer",
           "files": "file explorer", "calc": "calculator", "edge": "microsoft edge", "word": "word",
           "teams": "microsoft teams", "store": "microsoft store"}
SITES = {"youtube", "gmail", "github", "google", "chatgpt", "linkedin", "twitter", "reddit", "amazon", "flipkart",
         "wikipedia", "netflix", "instagram", "facebook"}
HOSTS = {"gmail": "mail.google.com", "chatgpt": "chatgpt.com", "wikipedia": "wikipedia.org",
         "twitter": "x.com", "flipkart": "flipkart.com", "amazon": "amazon.in"}


SITE_NAMES = {"yt": "youtube", "you tube": "youtube", "utube": "youtube", "u tube": "youtube", "why tee": "youtube", "y t": "youtube",
              "wiki": "wikipedia", "insta": "instagram", "fb": "facebook", "git hub": "github", "x": "twitter", "google maps": "maps"}
SEARCH = {"youtube": "https://www.youtube.com/results?search_query={}", "google": "https://www.google.com/search?q={}",
          "amazon": "https://www.amazon.in/s?k={}", "flipkart": "https://www.flipkart.com/search?q={}",
          "wikipedia": "https://en.wikipedia.org/w/index.php?search={}", "github": "https://github.com/search?q={}",
          "reddit": "https://www.reddit.com/search/?q={}", "twitter": "https://x.com/search?q={}",
          "linkedin": "https://www.linkedin.com/search/results/all/?keywords={}", "maps": "https://www.google.com/maps/search/{}"}
BROWSERS = {"google chrome": "chrome.exe", "microsoft edge": "msedge.exe", "brave": "brave.exe", "firefox": "firefox.exe"}


def site(name: str) -> str:
    """The usual name of a site however it was said: "yt" and "you tube" are youtube."""
    n = re.sub(r"\s+", " ", name.strip().lower().rstrip(".!?"))
    n = SITE_NAMES.get(n, n)
    return re.sub(r"\.(com|org|in)$", "", n) if re.sub(r"\.(com|org|in)$", "", n) in SEARCH else n


def search_url(name: str, query: str) -> str:
    return SEARCH[name].format(quote_plus(query))


def site_of(address: str) -> str | None:
    """Which searchable site an address bar is showing."""
    host = (urlsplit(address if "://" in address else "https://" + address).hostname or "").lower()
    if host.startswith("google.") or ".google." in f".{host}":
        return "maps" if "/maps" in address else "google" if host.removeprefix("www.").startswith("google.") else None
    return next((n for n in SEARCH if n != "maps" and n in host.split(".")), "twitter" if host == "x.com" else None)


def browser_program(exe: str) -> str | None:
    """Where Windows says this browser is installed."""
    import winreg

    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            path = winreg.QueryValue(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}").strip('"')
            if os.path.isfile(path):
                return path
        except OSError:
            continue
    return None


class Apps:
    def __init__(self) -> None:
        self.index: dict[str, tuple[str, str]] = {}

    def build(self) -> int:
        """List everything in the Start menu's app folder, Store apps included. Needs COM on this thread."""
        import win32com.client

        folder = win32com.client.Dispatch("Shell.Application").NameSpace("shell:AppsFolder")
        for item in folder.Items():
            if item.Name and not re.search(r"uninstall|readme|help|website|documentation", item.Name, re.I):
                self.index[item.Name.lower()] = (item.Name, item.Path)
        return len(self.index)

    def match(self, name: str) -> tuple[str, str] | None:
        q = re.sub(r"^(the|my)\s+|\s+(app|application|please)$", "", name.strip().lower().rstrip(".!?"))
        q = ALIASES.get(q, q)
        if q in self.index:
            return self.index[q]
        starts = sorted((k for k in self.index if k.startswith(q) or f" {q}" in k), key=len)
        if starts and len(q) > 2:
            return self.index[starts[0]]
        close = difflib.get_close_matches(q, self.index, 1, 0.78)
        return self.index[close[0]] if close else None

    @staticmethod
    def url(name: str) -> str | None:
        n = site(name).rstrip("/")
        if n in SITES:
            return "https://" + HOSTS.get(n, f"www.{n}.com")
        if re.match(r"^https?://\S+$", name.strip(), re.I):
            return name.strip()
        if re.match(r"^[\w-]+(\.[\w-]+)*\.(com|org|net|in|io|ai|dev|co|edu|gov)(\.[a-z]{2})?(/\S*)?$", n):
            return "https://" + name.strip().rstrip(".!?")
        return None

    def resolve(self, name: str) -> tuple[str, str, str] | None:
        """(kind, real name, launch target). An exact site name beats a partial app match: "youtube" is
        the site even when YouTube Music is installed."""
        exact = self.index.get(ALIASES.get(name.strip().lower(), name.strip().lower()))
        if exact:
            return "app", exact[0], rf"shell:AppsFolder\{exact[1]}"
        site = self.url(name)
        if site:
            return "url", site, site
        app = self.match(name)
        return ("app", app[0], rf"shell:AppsFolder\{app[1]}") if app else None

    @staticmethod
    def launch(resolved: tuple[str, str, str], cancelled=lambda: False, timeout: float = 6.0, program: str | None = None) -> tuple[bool, str]:
        kind, name, target = resolved
        before = set(win32.list_windows())
        if kind == "app":
            stem = name.lower()
            for h in win32.list_windows():
                t = win32.title(h).lower()
                if t == stem or t.endswith((f"- {stem}", f"— {stem}")):
                    ok = win32.focus(h)
                    return ok, f"switched to {name}" if ok else f"{name} is open but Windows would not bring it forward"
        old = win32.foreground(), win32.title(win32.foreground())
        if program:  # the browser the user named, rather than the default one
            subprocess.Popen([program, target])
        else:
            os.startfile(target)
        words = [x for x in re.split(r"\W+", name.lower()) if len(x) > 2 and x not in ("https", "www", "com", "microsoft")]
        end = time.perf_counter() + timeout
        while time.perf_counter() < end and not cancelled():
            fg = win32.foreground()
            t = win32.title(fg).lower() if fg else ""
            new = [h for h in win32.list_windows() if h not in before]
            if new and not cancelled():
                front = new[0]
                if win32.root(fg) == front or win32.focus(front):
                    return True, f"opened {name}"
            if t and (fg, win32.title(fg)) != old and (any(x in t for x in words) or kind == "url"):
                return True, f"opened {name}"
            time.sleep(0.03)
        return False, "cancelled" if cancelled() else f"{name} did not show a window within {timeout:.0f}s"
