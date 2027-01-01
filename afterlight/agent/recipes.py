"""Remember how a request was done, and next time do it without the language model.

A finished task made only of clicks, keys, scrolls and opens is saved as control roles and names, not
numbers. A replay finds each control again on the live screen and passes the same safety gate, so a
changed screen simply falls back to the model and the stale recipe is dropped. Typed text is never saved.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from ..screen.perceive import Snapshot, words
from .protocol import Cmd
from .reflex import clean

RELATIVE = re.compile(r"\b(new(est)?|latest|last|recent|first|second|third|next|previous|oldest|today|tomorrow|yesterday|now|"
                      r"unread|top|this|that|naya|pehla|aakhri|aaj|kal)\b|नया|पहला|आखिरी|आज|कल", re.I)
SAVED_OPS = {"click", "double", "right", "keys", "scroll", "open", "wait"}


@dataclass
class Step:
    op: str
    role: str = ""
    name: str = ""
    text: str = ""
    n: int = 0


class Recipes:
    def __init__(self, path: Path | None = None, limit: int = 200):
        self.path, self.limit = path, limit
        self.book: dict[str, list[dict]] = {}
        if path and path.exists():
            try:
                self.book = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.book = {}

    @staticmethod
    def key(said: str, app: str) -> str:
        return f"{app}|{clean(said).lower()}"

    def get(self, said: str, app: str) -> list[Step] | None:
        steps = self.book.get(self.key(said, app))
        return [Step(**s) for s in steps] if steps else None

    def put(self, said: str, app: str, steps: list[Step] | None) -> bool:
        """None marks a task that must not be replayed: it typed, looked, asked, or was never confirmed."""
        if not steps or len(steps) > 8 or RELATIVE.search(said) or any(s.op not in SAVED_OPS for s in steps):
            return False
        # A list row the user did not name was the model's choice for that day, not part of the request.
        if any(s.role in ("item", "treeitem", "link", "cell", "text", "ocr", "seen") and not words(s.name) & words(said) for s in steps):
            return False
        self.book.pop(self.key(said, app), None)
        self.book[self.key(said, app)] = [asdict(s) for s in steps]
        while len(self.book) > self.limit:
            self.book.pop(next(iter(self.book)))
        self._save()
        return True

    def drop(self, said: str, app: str) -> None:
        if self.book.pop(self.key(said, app), None):
            self._save()

    def _save(self) -> None:
        if self.path:
            self.path.write_text(json.dumps(self.book, ensure_ascii=False, indent=1), encoding="utf-8")


def bind(step: Step, snap: Snapshot) -> Cmd | None:
    """The same control on the current screen, or None unless exactly one matches."""
    if step.op not in ("click", "double", "right"):
        return Cmd(step.op, text=step.text, n=step.n)
    hits = [e for e in snap.elements if e.role == step.role and e.name == step.name and e.enabled]
    return Cmd(step.op, id=hits[0].id) if len(hits) == 1 else None
