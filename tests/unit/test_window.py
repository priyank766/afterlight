"""The app's window and the on-screen bar, drawn off-screen. Nothing appears, and nothing is started or saved outside a temporary folder."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6 import QtTest, QtWidgets

from afterlight.ui import window as W


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "STARTUP", tmp_path / "Afterlight.lnk")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    h = W.Home(W.Settings(tmp_path / "s.json"), ["Realtek Array", "Headset"])
    h.show()
    app.processEvents()
    yield h
    h.hide()


def test_a_typed_request_puts_the_window_away_first(home):
    got = []
    home.asked.connect(lambda t: got.append((t, home.isMinimized())))
    home.line.setText("  open chrome ")
    home.line.returnPressed.emit()
    QtTest.QTest.qWait(400)
    assert got == [("open chrome", True)] and home.line.text() == ""
    home._ask()
    QtTest.QTest.qWait(250)
    assert len(got) == 1, "an empty line asks for nothing"


def test_closing_quits(home):
    gone = []
    home.closed.connect(lambda: gone.append(1))
    home.close()
    assert gone == [1]


def test_the_send_button_becomes_stop(home):
    got = []
    home.stopped.connect(lambda: got.append("stop"))
    assert not home.send.isEnabled(), "nothing typed yet"
    home.busy(True)
    home.send.click()
    home.add("open chrome", "Done", True)
    assert got == ["stop"] and not home.busy_now


def test_the_bar_leaves_when_nothing_is_going_on(home):
    from afterlight.ui.overlay import Overlay
    ui = Overlay()
    QtTest.QTest.qWait(50)
    assert not ui.bar.isVisible(), "nothing to say at the start"
    ui.status("done", "Found it", hold_ms=100)
    QtTest.QTest.qWait(60)
    assert ui.bar.isVisible() and ui.bar.main.text() == "Found it"
    QtTest.QTest.qWait(500)
    assert not ui.bar.isVisible()
    ui.card("waiting", "Click “Send”?", ["Yes", "No"], "", True)
    QtTest.QTest.qWait(250)
    said = []
    ui.on_answer = said.append
    ui.bar.buttons.itemAt(0).widget().click()
    assert ui.bar.isVisible() and said == ["Yes"]


def test_closing_leaves_nothing_on_the_screen(home):
    """Even with a question open or a task running, and at once, not after an animation."""
    from afterlight.ui.overlay import Overlay
    ui = Overlay()
    ui.card("waiting", "Send it?", ["Yes", "No"], "", True)
    QtTest.QTest.qWait(80)
    assert ui.bar.isVisible() and ui.canvas.edge
    ui.shut()
    assert not ui.bar.isVisible() and not ui.canvas.isVisible()


def test_the_light_follows_what_is_going_on(home):
    home.show_state("ready", "Ready")
    assert home.stage.light.state == "idle"
    home.busy(True)
    assert home.stage.light.state == "thinking"
    home.busy(False)
    home.show_state("failed", "It did not load")
    assert home.stage.light.state == "failed" and home.state.text() == "It did not load"


def test_results_are_listed_newest_first(home):
    for i in range(55):
        home.add(f"request {i}", "done", i % 2 == 0)
    assert home.rows.count() == 51 and home.rows.itemAt(0).widget().findChildren(QtWidgets.QLabel)[1].text() == "Request 54"


def test_model_button_follows_the_state(home):
    asked = []
    home.model_wanted.connect(asked.append)
    home.show_state("loading", "…")
    assert not home.model.isEnabled()
    home.show_state("ready", "Ready")
    home.model.click()
    home.show_state("off", "Off")
    home.model.click()
    assert asked == [False, True]


def test_start_with_windows(home, monkeypatch):
    made = []
    monkeypatch.setattr(W, "shortcut", lambda at, args="": (made.append(args), at.write_text("x")))
    home.boot.setChecked(True)
    assert W.STARTUP.exists() and "--hidden" in made[0]
    home.boot.setChecked(False)
    assert not W.STARTUP.exists()


def test_settings_survive_and_damage_is_ignored(tmp_path):
    p = tmp_path / "s.json"
    W.Settings(p).keep(mic="Headset", ask_every=True)
    assert dict(W.Settings(p)) == {"mic": "Headset", "ask_every": True, "problem_log": False}
    for bad in ("{", "[]", '{"mic": 5, "ask_every": "yes", "other": 1}'):
        p.write_text(bad)
        assert dict(W.Settings(p)) == {"mic": "", "ask_every": False, "problem_log": False}


def test_the_problem_log_is_off_until_switched_on(home):
    asked = []
    home.log_wanted.connect(asked.append)
    assert not home.diary.isChecked()
    home.diary.click()
    assert asked == [True]
