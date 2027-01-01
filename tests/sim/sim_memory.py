"""Does remembering earlier routes help? Each request in other words, once with an empty memory and once after a similar one.

python -m pytest -q -s tests/sim/sim_memory.py   (server must be running; nothing real is touched)"""
import pytest

from afterlight.agent.loop import Agent
from afterlight.agent.routes import Routes
from tests.sim import sim_qwen as S
from tests.unit.test_agent import desk  # noqa: F401

PAIRS = {  # task done first: the same wish in other words
    "setting two levels down": "switch the night light on please",
    "into the basket": "put a blue backpack in the basket",
    "find, open, answer": "what is the cooking time of paneer tikka",
    "search and play the right one": "put on raj gupta's live concert",
    "bill amount": "what do i owe on my power bill",
    "form then answer": "cheapest train from pune to goa",
}
ROUTES = {n: Routes() for n in PAIRS}


@pytest.mark.parametrize("name", PAIRS)
@pytest.mark.parametrize("when", ["cold", "first", "again"])
def test_memory(desk, monkeypatch, name, when):  # noqa: F811
    routes = Routes() if when == "cold" else ROUTES[name]
    monkeypatch.setattr(S, "Agent", lambda *a, **k: Agent(*a, routes=routes, **k))
    if when != "first":
        tabs, front, _, check, *rest = S.T[name]
        monkeypatch.setitem(S.T, name, (tabs, front, PAIRS[name], check, *rest))
    print(f"\n[{when}] advice: {routes.all if when == 'again' else '-'}", end="")
    S.test_task(desk, monkeypatch, name)
