"""Words that speech recognition probably got wrong, judged by what is on the screen and in memory.

Names are what it mishears most: "Baner" becomes "Vayner", "Wattpay" becomes "what pay". When a heard word is nowhere on the
screen but sounds like one that is, the model is told so. Nothing is replaced: only the model sees the whole sentence."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from ..screen import perceive

_CLASS = {c: str(i) for i, cs in enumerate(("bpfvw", "cgjkqsxz", "dt", "l", "mn", "r"), 1) for c in cs}
NEAR = 0.82
_PLAIN = set("first second third fourth last next this that with from back open close play pause send save find type click press scroll turn into some more".split())


def key(word: str) -> str:
    """The consonants, by the way they are spoken: b, p, f and v are easily taken for each other, and so are d and t."""
    w = re.sub(r"ph", "f", re.sub(r"[^a-z]", "", word.lower()))
    return re.sub(r"(.)\1+", r"\1", "".join(_CLASS.get(c, "") for c in w))


def alike(a: str, b: str) -> float:
    ratio = lambda x, y: SequenceMatcher(None, x, y, autojunk=False).ratio()
    return (ratio(a.lower(), b.lower()) + ratio(key(a), key(b))) / 2


def misheard(said: str, names: list[str], n: int = 3) -> list[tuple[str, str]]:
    """(what was heard, what it may have been), the surest first."""
    words = re.findall(r"[A-Za-z']+", said)
    there = {w.lower(): w for name in names for w in re.findall(r"[A-Za-z]{4,}", name)}
    known = set(there) | perceive.COMMON | _PLAIN
    out: dict[str, tuple[float, str, str]] = {}
    for i, w in enumerate(words):
        for heard in (w, " ".join(words[i:i + 2]) if i + 1 < len(words) else ""):
            flat = heard.replace(" ", "")
            if len(flat) < 4 or w.lower() in known and " " not in heard or any(x.lower() in there for x in heard.split()) or {perceive._stem(x.lower()) for x in heard.split()} & {perceive._stem(x) for x in there}:
                continue
            best = max(((alike(flat, t), t) for t in there), default=(0, ""))
            if best[0] >= (NEAR if " " not in heard else 0.84) and best[1] not in said.lower().split():
                if best[0] > out.get(best[1], (0,))[0]:
                    out[best[1]] = best[0], heard, there[best[1]]
    return [(h, t) for _, h, t in sorted(out.values(), reverse=True)[:n]]
