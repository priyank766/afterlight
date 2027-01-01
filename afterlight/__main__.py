"""python -m afterlight --gpu      the app: loads the model on the GPU (plug the charger in) and listens for Caps Lock
   python -m afterlight            the same, using a model server that is already running
   python -m afterlight --say "open notepad"   run one typed request, no microphone"""
from __future__ import annotations

import argparse
import signal
import sys
import threading

from . import DATA, NAME
from . import model as B
from .screen import win32
from .agent.memory import Told


def main() -> int:
    ap = argparse.ArgumentParser(prog="afterlight")
    ap.add_argument("--gpu", action="store_true", help="start the model on the GPU")
    ap.add_argument("--cpu", action="store_true", help="start the model on the CPU only (slow, for testing)")
    ap.add_argument("--hidden", action="store_true", help="start in the tray, without opening the window")
    ap.add_argument("--shortcuts", action="store_true", help="put the app on the desktop and in the Start menu, then exit")
    ap.add_argument("--say", help="run one request and exit")
    ap.add_argument("--mic", help="part of a microphone's name; by default the laptop's own is preferred over Bluetooth")
    ap.add_argument("--ask-every", action="store_true", help="confirm every single action")
    ap.add_argument("--seconds", type=float, help="quit by itself, for testing")
    a = ap.parse_args()
    if sys.stdout is None:  # started without a console
        sys.stdout = sys.stderr = open(DATA / "app.log", "w", encoding="utf-8", buffering=1)
    win32.set_dpi_aware()
    win32.own_taskbar_icon()

    from PySide6 import QtCore, QtNetwork, QtWidgets

    from .voice import ears as E
    from .agent.loop import Agent
    from .screen.apps import Apps
    from .ui.overlay import Overlay
    from .agent.recipes import Recipes
    from .agent.routes import Routes
    from .screen.takeover import InputWatch
    from .ui.theme import icon
    from .agent.diary import Diary
    from .ui.window import MENU, Home, Settings, shortcut

    app = QtWidgets.QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    if a.shortcuts:
        for at in (QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.DesktopLocation) + f"/{NAME}.lnk", MENU):
            shortcut(at)
            print("made", at)
        return 0
    # Two copies would both answer the talk key. A second start only opens the window of the first.
    door = f"{NAME}-{win32.session()}"
    knock = QtNetwork.QLocalSocket()
    knock.connectToServer(door)
    if knock.waitForConnected(300):
        print(f"{NAME} is already running.", flush=True)
        return 0
    only = QtNetwork.QLocalServer()
    only.setSocketOptions(QtNetwork.QLocalServer.UserAccessOption)
    only.listen(door)

    signal.signal(signal.SIGINT, lambda *_: app.exit(0))
    tick = QtCore.QTimer(interval=200)
    tick.timeout.connect(lambda: None)  # lets Python see Ctrl+C
    tick.start()

    settings = Settings(DATA / "settings.json")
    ui, brain = Overlay(), B.Brain()
    home = Home(settings, E.mics())
    only.newConnection.connect(home.open)

    def leave() -> None:
        """Quit, with everything off the screen at once: the bar, the light at the edges, drawings and the tray icon."""
        ui.shut()
        tray.hide()
        app.exit(0)

    home.closed.connect(leave)
    tray = QtWidgets.QSystemTrayIcon(icon(), toolTip=f"{NAME}: hold Caps Lock and speak")
    menu = QtWidgets.QMenu()
    menu.addAction(f"Open {NAME}", home.open)
    menu.addAction(f"Quit {NAME}", leave)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda why: home.open() if why == QtWidgets.QSystemTrayIcon.Trigger else None)
    tray.show()
    if not (a.hidden or a.say):
        home.open()

    agent = Agent(ui, brain, Apps(), a.ask_every or settings["ask_every"], DATA / "timings.jsonl",
                  recipes=Recipes(DATA / "recipes.json"), routes=Routes(DATA / "routes.json"),
                  told=Told(DATA / "remembered.json"))
    agent.diary = Diary(DATA / "problems.jsonl", settings["problem_log"])
    ui.on_answer = agent.answers.put

    class Bridge(QtCore.QObject):  # other threads speak to the window through these
        started = QtCore.Signal()
        result = QtCore.Signal(str, str, bool)
        model = QtCore.Signal(str, str)
        heard_ready = QtCore.Signal(object)
        away = QtCore.Signal()

    to = Bridge()
    to.started.connect(lambda: home.busy(True))
    to.result.connect(home.add)
    to.model.connect(home.show_state)
    to.away.connect(home.away, QtCore.Qt.BlockingQueuedConnection)
    agent.on_start, agent.on_result = to.started.emit, to.result.emit
    ui.bar.level = home.stage.level = lambda: live["ears"].level if live["ears"] else 0.0
    live = {"server": None, "ears": None}

    def load() -> None:
        to.model.emit("loading", "Loading the model…")
        ui.status("thinking", "Getting ready…")
        try:
            if (a.gpu or a.cpu) and not brain.alive():
                live["server"] = B.start_server(cpu=a.cpu)
            if not brain.alive():
                raise RuntimeError("no model server is running; start with --gpu")
            if agent.ready.is_set():  # loaded again later: read the instructions again as well
                brain.warm(B.system_part())
            to.model.emit("ready", "Let go when you’re done")
            ui.status("idle", "Ready. Hold Caps Lock and speak", hold_ms=6000)
        except Exception as e:
            print("model:", e)
            to.model.emit("failed", f"The model did not load: {e}. Simple commands such as “open Chrome” still work.")
            ui.status("failed", "The model is not running", "Simple commands still work", hold_ms=8000)

    def begin() -> None:
        load()
        agent.start()
        folder = E.find_model(B.ROOT)
        if folder and not a.say:
            names = DATA / "names.txt"  # the user's own words to listen for, one per line
            to.heard_ready.emit(E.Recognizer(folder, names=names.read_text(encoding="utf-8").splitlines() if names.exists() else []))

    def listen(rec) -> None:  # on the window's thread, where the sound library was started
        ears = E.Ears(rec, lambda t: None if agent.card_open else ui.status("listening", t or "Listening…"),
                      lambda t, ms: agent.heard(t), agent.names_on_screen)
        ears.start()
        live["ears"] = ears
        use_mic(settings["mic"] if a.mic is None else a.mic)

    def use_mic(name: str) -> None:
        if live["ears"]:
            try:
                live["ears"].start_mic(name)
            except Exception as e:
                ui.status("failed", "I can't open the microphone", str(e)[:120], hold_ms=8000)

    def pick_mic(name: str) -> None:
        settings.keep(mic=name)
        use_mic(name)

    def careful(on: bool) -> None:
        settings.keep(ask_every=on)
        agent.ask_every = on

    def keep_log(on: bool) -> None:
        settings.keep(problem_log=on)
        agent.diary.on = on

    def model(on: bool) -> None:
        if on:
            a.gpu = a.gpu or not a.cpu
            threading.Thread(target=load, daemon=True).start()
            return
        agent.halt("Stopped")
        if live["server"]:
            live["server"].terminate()
            live["server"] = None
            home.show_state("off", "The model is off. Simple commands such as “open Chrome” still work.")
        else:
            home.show_state("ready", "The model was started by another program, so close it there.")

    to.heard_ready.connect(listen)
    home.asked.connect(agent.heard)
    home.stopped.connect(lambda: agent.halt("Stopped"))
    home.mic_chosen.connect(pick_mic)
    home.ask_every.connect(careful)
    home.log_wanted.connect(keep_log)
    home.model_wanted.connect(model)

    def talk(down: bool) -> None:
        ears = live["ears"]
        if ears is None:
            return
        if down:
            ears.press()
            if home.isActiveWindow():
                to.away.emit()  # the request is about the window behind
            agent.talk_started()
            if not agent.card_open:
                ui.status("listening", "Listening…")
        else:
            ears.release()

    watch = InputWatch(agent.human, lambda: agent.halt("Stopped"), talk)
    watch.start()
    watch.ready.wait(3)
    if not watch.ready.is_set():
        ui.status("failed", "I can't see the Caps Lock key", f"Quit {NAME} and start it again")
    threading.Thread(target=begin, daemon=True, name="begin").start()
    if a.say:
        def once():
            agent.ready.wait()
            agent.heard(a.say)
            agent.jobs.put(("quit", None))
            agent.join()
            QtCore.QThread.msleep(1500)
            app.exit(0)
        threading.Thread(target=once, daemon=True).start()
    if a.seconds:
        def report():
            ears = live["ears"]
            print(f"ready: agent {agent.ready.is_set()} | apps {len(agent.apps.index)} | talk key {watch.ready.is_set()} | "
                  f"mic {bool(ears and len(ears.ring))} | model {brain.alive()} | {home.state.text()}", flush=True)
            app.exit(0)
        QtCore.QTimer.singleShot(int(a.seconds * 1000), report)
    print(f"{NAME} is running. Hold Caps Lock and speak. Esc twice stops a task.", flush=True)
    try:
        return app.exec()
    finally:
        if live["server"]:
            live["server"].terminate()


if __name__ == "__main__":
    raise SystemExit(main())
