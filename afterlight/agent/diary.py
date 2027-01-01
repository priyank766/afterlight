"""The problem log: what was heard, what was on the screen, what the model answered and what came of it.

It is off unless the user turns it on in the settings, because it holds their words and the text of their windows. It stays
on this laptop, in problems.jsonl, and only the most recent part is kept."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

LIMIT = 4_000_000  # bytes; a request takes about 10,000 to 40,000


class Diary:
    def __init__(self, path: Path | None = None, on: bool = False) -> None:
        self.path, self.on, self.lock = path, on, threading.Lock()  # speech and the agent write from their own threads

    def add(self, kind: str, **what) -> None:
        if not (self.on and self.path):
            return
        try:
            with self.lock:
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind, **what}, ensure_ascii=False) + "\n")
                if self.path.stat().st_size > LIMIT:
                    lines = self.path.read_text(encoding="utf-8").splitlines(keepends=True)
                    self.path.write_text("".join(lines[len(lines) // 2:]), encoding="utf-8")
        except OSError as e:  # a full disk must not stop the task
            print("problem log:", e)
