"""What was learned from earlier tasks: which way worked in an app or on a site, and which did not.

A route is the names of the things used, never what was typed. The closest ones are shown to the model as advice
when it is in the same place again; it still has to look at the screen and decide."""
from __future__ import annotations

import json
from pathlib import Path

from ..screen import perceive

LIMIT = 300


class Routes:
    def __init__(self, path: Path | None = None):
        self.path, self.all, self.last = path, [], None
        try:
            self.all = json.loads(path.read_text(encoding="utf-8")) if path else []
        except (OSError, ValueError):
            self.all = []

    def add(self, place: str, asked: str, steps: list[str], worked: bool) -> None:
        if not place or not steps:
            return
        self.last = {"place": place, "asked": asked[:120], "steps": steps[:8], "worked": worked}
        self.all = [r for r in self.all if (r["place"], r["asked"]) != (place, self.last["asked"]) or r["worked"] != worked]
        self.all = (self.all + [self.last])[-LIMIT:]
        self._save()

    def wrong(self) -> None:
        """The user said the last result was not right."""
        if self.last:
            self.last["worked"] = False
            self._save()

    def near(self, place: str, asked: str, n: int = 2) -> list[str]:
        want = perceive.tokens(asked) - perceive.COMMON
        def score(r: dict) -> float:
            has = perceive.tokens(r["asked"] + " " + " ".join(r["steps"])) - perceive.COMMON
            return len(want & has) / (len(want) or 1)
        best = sorted((r for r in self.all if r["place"] == place and score(r) >= 0.34), key=score, reverse=True)[:n]
        return [f"{'worked' if r['worked'] else 'did NOT work'} for {r['asked']!r}: " + ", then ".join(r["steps"]) for r in best]

    def _save(self) -> None:
        if self.path:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.all, ensure_ascii=False, indent=0), encoding="utf-8")
            tmp.replace(self.path)
