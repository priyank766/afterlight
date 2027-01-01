"""Afterlight: a voice agent for Windows that runs on your own machine."""
from pathlib import Path

NAME = "Afterlight"  # what the app is called everywhere it shows itself
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"  # made while running: settings, logs and what was learned. Never in the repository.
DATA.mkdir(exist_ok=True)
