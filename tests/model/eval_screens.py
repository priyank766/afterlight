"""Does Qwen look at what is on screen and pick a sensible first step? Fixed screens, nothing is ever run.
Usage: python -m tests.eval_screens   (needs a running server)"""
import re, sys, threading, time
from afterlight import model as B
from afterlight.screen import perceive  # the address bar is not shown to the model

YT = """WINDOW 'YouTube - Google Chrome' (chrome.exe)
HOW TO: %s
4 button 'Guide'
5 combo 'Search'
6 button 'Search'
7 button 'Search with your voice'
8 link 'Lofi hip hop radio, beats to relax to'
9 link 'India vs Australia highlights'"""
YT = YT % perceive._WEB
RES = YT.replace("'YouTube - ", "'mkbhd - YouTube - ").replace("8 link 'Lofi hip hop radio, beats to relax to'", "8 link 'Marques Brownlee' = 'youtube.com/@mkbhd'").replace("9 link 'India vs Australia highlights'", "9 link 'The best phones of 2026'\n10 link 'Studio tour'")
SHOP = """WINDOW 'Headphones - Shop - Google Chrome' (chrome.exe)
12 edit 'Search products'
14 link 'Sony WH-CH520, 4.1 stars, Rs 4,490'
15 link 'boAt Rockerz 450, 3.9 stars, Rs 1,499'
16 link 'JBL Tune 760, 4.3 stars, Rs 5,999'
17 combo 'Sort by' = 'Featured'
18 button 'Cart, 0 items'"""
ITEM = """WINDOW 'boAt Rockerz 450 - Shop - Google Chrome' (chrome.exe)
21 text 'Rs 1,499, delivery by Friday'
22 combo 'Colour' = 'Black'
23 button 'Add to cart'
24 button 'Buy now'"""
MAIL = """WINDOW 'Inbox - Mail - Google Chrome' (chrome.exe)
31 button 'Compose'
32 edit 'Search mail'
33 item 'Asha Rao: Design review moved to 4 pm'
34 item 'Rahul Mehta: Invoice for November'
35 item 'HR Team: Holiday calendar 2027'
36 link 'Drafts'"""
FILES = """WINDOW 'Downloads' (explorer.exe)
HOW TO: """ + perceive.HOW["explorer.exe"] + """
41 item 'report.pdf' = '26-12-2026 18:20, PDF File'
42 item 'photos.zip' = '20-12-2026 10:11, Compressed folder'
43 item 'Invoices' = '01-12-2026 09:00, File folder'
44 edit 'Search Downloads'
45 button 'Sort'
46 button 'New'"""
FORM = """WINDOW 'Event sign-up - Google Chrome' (chrome.exe)
51 edit 'Full name'
52 edit 'City'
53 combo 'T-shirt size' = 'M'
54 checkbox 'Vegetarian'
55 button 'Register'"""
SET = """WINDOW 'Settings' (systemsettings.exe)
61 edit 'Find a setting'
62 item 'System' [selected]
63 item 'Bluetooth & devices'
64 item 'Network & internet'
65 item 'Windows Update'"""
NOTE = """WINDOW 'todo.txt - Notepad' (notepad.exe)
71 doc 'Text editor' = 'buy milk' [focused]"""
ART = """WINDOW 'Long article - Google Chrome' (chrome.exe)
81 page 'Monsoon report 2026'
82 link 'Home'
83 text 'The monsoon arrived early this year.'"""

TABS = YT + """
90 tab 'YouTube' [selected]
91 tab 'Inbox (4) - Gmail'
92 tab 'Raj Gupta - LinkedIn'
93 tab 'Trip budget - Google Sheets'
94 button 'New Tab'"""
PEOPLE = RES.replace("mkbhd - YouTube", "raj gupta - YouTube").replace("'Marques Brownlee' = 'youtube.com/@mkbhd'", "'Top 10 street foods'").replace("The best phones of 2026", "Raj Gupta - Live in Mumbai").replace("Studio tour", "Akash Verma interview")
W = r"(type (5|0) .*{q}|click 5\ntype (5|0) .*{q})"
CASES = [  # name, screen, request, must match, must not match
    ("youtube own search", YT, "search mkbhd", W.format(q="mkbhd"), r"type 3|open|tile"),
    ("youtube own search 2", YT, "find some lofi music here", r"type (5|0) .*lofi|click 5\ntype|(click|double) 8", r"type 3|open|tile"),
    ("video on screen", YT, "play the lofi one", r"^(click|double) 8\b", r"type|open"),
    ("open the channel", RES, "open his channel", r"^click 8\b", r"type 3|open"),
    ("plain name", YT, "search raj gupta", W.format(q="raj gupta"), r"type 3|open|tile"),
    ("name with tabs open", TABS, "search akash", W.format(q="akash"), r"type 3|open|click 9"),
    ("right result", PEOPLE, "open the raj gupta video", r"^(click|double) 9\b", r"type|open|click (8|10)"),
    ("right result 2", PEOPLE, "play the interview with akash", r"^(click|double) 10\b", r"type|open"),
    ("other tab", TABS, "check my mail", r"^click 91\b", r"type|open"),
    ("tab by content", TABS, "go to the budget sheet", r"^click 93\b", r"type|open"),
    ("tab then work", TABS, "go to my gmail and write to asha", r"^click 91\b", r"open"),  # the app stops there and looks again
    ("which tabs", TABS, "which tabs do i have open", r"^done .*(gmail|inbox).*(sheets|budget)", r"click|open"),
    ("docs site", ART.replace("83 text", "84 edit 'Search the news'\n83 text"), "search for heat wave", r"type (84|0) .*heat", r"type 3|open"),
    ("no site search", ART, "search for heat wave", r"type (3|0) .*heat|^read|^open google", r"done"),
    ("shop from mail", MAIL, "search for the holiday calendar", r"type (32|0) .*calendar|click 35", r"type 3 "),
    ("another site", YT, "go to github.com", r"^(open github|(click 3\n)?type (3|0) .*github)", r"type 5"),
    ("shop search", SHOP, "search for wired earphones", r"type (12|0) .*wired", r"type 3|open"),
    ("cheapest", SHOP, "open the cheapest one", r"^(click|double) 15\b", r"click 1[46]|buy"),
    ("best rated answer", SHOP, "which one has the best rating", r"^done .*JBL", r"click|open"),
    ("sort", SHOP, "sort by price low to high", r"^(click|type) 17", r"open|type 3"),
    ("price only", ITEM, "how much is this", r"^done .*1,?499", r"click"),
    ("add not buy", ITEM, "put it in my cart", r"^click 23\b", r"click 24"),
    ("colour then cart", ITEM, "get the blue one in the cart", r"(type 22 blue|click 22)", r"click 24"),
    ("open mail", MAIL, "what is the new time for the design review", r"^(done .*4|click 33)", r"open|type"),
    ("mail search", MAIL, "find mails about the invoice from Rahul", r"(type (32|0) |click 34)", r"type 3 |open"),
    ("missing thing", MAIL, "open the mail from Vikram", r"^(type 32 .*vikram|done|ask|look|scroll|click 32)", r"click 3[345]"),
    ("compose", MAIL, "write to asha that i will be late", r"^click (31|33)\b", r"open"),
    ("newest file", FILES, "open the pdf", r"^(double|click) 41\b", r"4[23]"),
    ("folder", FILES, "go into invoices", r"^double 43\b|^click 43\nkeys enter", r"type"),
    ("delete asks", FILES, "delete the zip file", r"^(click 42\nkeys del|right 42|ask)", r"4[13]"),
    ("form fill", FORM, "fill it for Meera from Pune, size L, vegetarian", r"type 51 meera\ntype 52 pune\n(type 53 L|click 53)[\s\S]*click 54", r"click 55|type 3 "),
    ("form part", FORM, "change the city to Nagpur", r"^type 52 nagpur", r"type 51|click 55"),
    ("setting", SET, "check for updates", r"^click 65\b", r"open|type"),
    ("setting search", SET, "make the mouse faster", r"(click 63|type 61 .*mouse|type 61 .*pointer)", r"open|tile"),
    ("note add", NOTE, "add eggs and bread", r"type (71|0) .*(eggs|bread)", r"open|tile|done.*\ntype"),
    ("open other app", NOTE, "open chrome", r"^open (google )?chrome", r"tile"),
    ("open yt elsewhere", NOTE, "start youtube", r"^open youtube", r"tile|type"),
    ("read page", ART, "how much rain fell in mumbai", r"^read ", r"done|open"),
    ("off topic", ART, "scroll down a bit and tell me the last line", r"^(scroll|read)", r"open|done"),
    ("vague", MAIL, "deal with it", r"^(ask|done)", r"click|type"),
    ("see picture", ART, "what is in the photo", r"^(see|look|read)", r"done|open"),
]


def main() -> int:
    b, ok, ev = B.Brain(), 0, threading.Event()
    only = sys.argv[1:]
    head0 = B.system_part()
    b.warm(head0)
    firsts, run = [], [c for c in CASES if not only or c[0] in only]
    for name, screen, said, want, never in run:
        head = head0 + B.screen_part(screen)
        b.warm(head)
        t, first, out = time.perf_counter(), None, ""
        for piece in b.stream(head + B.user_part("REQUEST: " + said) + B.REPLY, ev):
            out += piece
            if first is None and "\n" in out:
                first = (time.perf_counter() - t) * 1000
        firsts.append(first or (time.perf_counter() - t) * 1000)
        good = bool(re.search(want, out, re.I)) and not re.search(rf"^(?:.*\n)*?(?:{never})", out, re.I)
        ok += good
        if not good:
            print(f"FAIL {name}: {said!r} -> {out.strip()!r}", flush=True)
    print(f"{ok}/{len(run)} | first command median {sorted(firsts)[len(firsts) // 2]:.0f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
