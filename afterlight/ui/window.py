"""The app's own window: say or type a request, see what was done, and a page of settings. Closing it quits the app."""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from .. import DATA, NAME, ROOT
from . import theme as X

Qt = QtCore.Qt
STARTUP = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup" / f"{NAME}.lnk"
MENU = STARTUP.parent.parent / STARTUP.name  # the Start menu
RESTING = dict(loading="loading", ready="idle", off="stopped")  # the light in the glass for each state
EXAMPLES = ("Open Chrome and search for running shoes", "Turn on night light", "What does my last mail say?")


STYLE = f"""
    #page {{ background: {X.INK}; }} #scroll, #rows {{ background: transparent; border: 0; }}
    QLabel {{ color: {X.TEXT}; font: 400 14px {X.SANS}; background: transparent; }}
    #name {{ font: 600 16px {X.SHOW}; }} #title {{ font: 600 28px {X.SHOW}; }} #hero {{ font: 600 28px {X.SHOW}; }}
    #soft {{ color: {X.SOFT}; font: 400 13px {X.SANS}; }} #strong {{ font: 600 14px {X.SANS}; }}
    #head {{ color: {X.MINT}; font: 600 13px {X.SANS}; }} #rule {{ background: rgba(255,255,255,20); }}
    #ok, #bad {{ font: 14px {X.ICONS}; color: {X.MINT}; }} #bad {{ color: {X.RED}; }}
    #cap {{ background: rgba(255,255,255,28); border: 0; border-radius: 10px; padding: 5px 13px 6px 13px; font: 600 21px {X.SHOW}; }}
    #tool {{ background: transparent; color: {X.SOFT}; border: 2px solid transparent; border-radius: 12px; font: 17px {X.ICONS}; }}
    #tool:hover {{ background: #171B22; color: {X.TEXT}; }} #tool:focus {{ border-color: {X.MINT}; }}
    #idea {{ background: transparent; color: {X.TEXT}; border: 1px solid transparent; border-radius: 12px; padding: 9px 14px; font: 400 14px {X.SANS}; }}
    #idea:hover {{ background: rgba(255,255,255,16); }} #idea:focus {{ border-color: {X.MINT}; }}
    #ask {{ background: rgba(9,13,16,226); border: 1px solid rgba(255,255,255,34); border-radius: 18px; }} #ask[on="true"] {{ border-color: rgba(125,245,208,120); }}
    QLineEdit {{ background: transparent; border: 0; color: {X.TEXT}; font: 400 15px {X.SANS}; selection-background-color: #1F6F60; }}
    #send {{ background: {X.TEXT}; color: {X.INK}; border: 2px solid {X.TEXT}; border-radius: 14px; font: 16px {X.ICONS}; }}
    #send:hover {{ background: #FFFFFF; }} #send:disabled {{ background: #171B22; border-color: #171B22; color: {X.SOFT}; }} #send:focus {{ border-color: {X.MINT}; }}
    #plain, QComboBox {{ background: #1A1F27; color: {X.TEXT}; border: 1px solid {X.LINE}; border-radius: 11px; padding: 7px 14px; font: 600 13px {X.SANS}; }}
    #plain:hover, QComboBox:hover {{ border-color: {X.SOFT}; }} #plain:focus, QComboBox:focus {{ border-color: {X.MINT}; }}
    QComboBox {{ font-weight: 400; padding-right: 26px; }} QComboBox::drop-down {{ border: 0; width: 26px; }}
    QComboBox::down-arrow {{ image: url("{(Path(__file__).parent / 'down.svg').as_posix()}"); width: 12px; height: 12px; }}
    QComboBox QAbstractItemView {{ background: {X.GLASS}; color: {X.TEXT}; border: 1px solid {X.LINE}; selection-background-color: #1A1F27; selection-color: {X.TEXT}; outline: 0; padding: 4px; }}
    QToolTip {{ background: {X.GLASS}; color: {X.TEXT}; border: 1px solid {X.LINE}; padding: 4px; }}
    QScrollBar:vertical {{ width: 8px; background: transparent; }} QScrollBar::handle:vertical {{ background: {X.LINE}; border-radius: 4px; min-height: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: transparent; }}"""


class Stage(QtWidgets.QWidget):
    """The light along the bottom of the window. It shows the same states as the bar on the screen."""

    TALL = 400

    def __init__(self) -> None:
        super().__init__()
        self.light, self.level = X.Light(floor=.755, tallest=400, spread=1.7), lambda: 0.0
        self.clock = QtCore.QTimer(self, interval=33)
        self.clock.timeout.connect(self._tick)

    def turn(self, state: str) -> None:
        self.light.state = state
        if not X.moving():
            self.light.settle()
            self.update()

    def showEvent(self, _) -> None:
        self.light.settle()
        if X.moving():
            self.clock.start()

    def _tick(self) -> None:
        if not self.isVisible() or self.window().isMinimized():
            return self.clock.stop()  # showEvent starts it again
        if self.window().isActiveWindow() or self.light.state != "idle":  # nobody is looking: rest
            self.light.step(self.level())
            self.update()

    def paintEvent(self, _) -> None:
        self.light.paint(QtGui.QPainter(self), QtCore.QRectF(self.rect()), 0, bare=True)


class Settings(dict):
    def __init__(self, path: Path) -> None:
        super().__init__(mic="", ask_every=False, problem_log=False)
        self.path = path
        try:
            kept = json.loads(path.read_text(encoding="utf-8"))
            self.update({k: v for k, v in kept.items() if k in self and type(v) is type(self[k])})
        except (OSError, ValueError, AttributeError):
            pass  # none yet, or damaged: the usual ones will do

    def keep(self, **new) -> None:
        self.update(new)
        self.path.write_text(json.dumps(self, indent=1), encoding="utf-8")


def shortcut(at: Path | str, args: str = "--gpu") -> None:
    """A shortcut that starts the app without a console window."""
    import win32com.client

    link = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(at))
    link.TargetPath = str(Path(sys.executable).with_name("pythonw.exe"))
    link.Arguments, link.WorkingDirectory = f"-m afterlight {args}", str(ROOT)
    pic = DATA / "app.ico"
    if not pic.exists():
        X.save_ico(str(pic))
    link.IconLocation = str(pic)
    link.Save()


def label(text: str, name: str = "", wrap: bool = False) -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel(text, objectName=name)
    lab.setTextFormat(Qt.PlainText)
    lab.setWordWrap(wrap)
    return lab


class Switch(QtWidgets.QCheckBox):
    """An on/off switch. It is a checkbox underneath, so the keyboard and screen readers work as usual."""

    def __init__(self, name: str, on: bool) -> None:
        super().__init__(checked=on)
        self.setAccessibleName(name)
        self.setFixedSize(46, 28)
        self.setCursor(Qt.PointingHandCursor)
        self.at = float(on)
        self.slide = QtCore.QVariantAnimation(self, duration=140, easingCurve=QtCore.QEasingCurve.OutCubic)
        self.slide.valueChanged.connect(self._moved)
        self.toggled.connect(self._go)

    def _moved(self, v: float) -> None:
        self.at = v
        self.update()

    def _go(self, on: bool) -> None:
        self.slide.stop()
        if not X.moving() or not self.isVisible():
            return self._moved(float(on))
        self.slide.setStartValue(self.at)
        self.slide.setEndValue(float(on))
        self.slide.start()

    def hitButton(self, pos: QtCore.QPoint) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setOpacity(1 if self.isEnabled() else 0.45)
        if self.hasFocus():
            p.setPen(QtGui.QPen(QtGui.QColor(X.MINT), 1.5))
            p.drawRoundedRect(QtCore.QRectF(1, 1, 44, 26), 13, 13)
        p.setPen(QtGui.QPen(QtGui.QColor(X.SOFT if self.at < 0.5 else X.MINT), 1))
        p.setBrush(QtGui.QColor(X.MINT if self.at >= 0.5 else "#1A1F27"))
        p.drawRoundedRect(QtCore.QRectF(4.5, 4.5, 37, 19), 9.5, 9.5)
        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor(X.INK if self.at >= 0.5 else X.SOFT))
        p.drawEllipse(QtCore.QPointF(14 + 18 * self.at, 14), 6, 6)


class Home(QtWidgets.QWidget):
    asked = QtCore.Signal(str)
    stopped = QtCore.Signal()
    mic_chosen = QtCore.Signal(str)
    ask_every = QtCore.Signal(bool)
    log_wanted = QtCore.Signal(bool)
    model_wanted = QtCore.Signal(bool)
    closed = QtCore.Signal()

    def __init__(self, settings: Settings, mics: list[str]) -> None:
        super().__init__(objectName="page")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setWindowTitle(NAME)
        self.setWindowIcon(X.icon())
        self.resize(460, 660)
        self.setMinimumSize(400, 560)
        self.busy_now, self.last = False, ("loading", "")
        self.pages = QtWidgets.QStackedLayout(self)
        self.pages.addWidget(self._main())
        self.pages.addWidget(self._settings(settings, mics))
        QtGui.QShortcut(QtGui.QKeySequence(Qt.Key_Escape), self, activated=lambda: self._page(0))
        self._dress()
        self.show_state("loading", "Starting…")

    # ------------------------------------------------------------ building it
    def _main(self) -> QtWidgets.QWidget:
        self.front = page = QtWidgets.QWidget()
        self.stage = Stage()
        self.stage.setParent(page)  # behind everything else; resizeEvent keeps it at the bottom
        self.stage.setAttribute(Qt.WA_TransparentForMouseEvents)
        box = QtWidgets.QVBoxLayout(page)
        box.setContentsMargins(24, 12, 24, 24)
        box.setSpacing(0)
        logo = QtWidgets.QLabel()
        pic = X.picture(52)
        pic.setDevicePixelRatio(2)
        logo.setPixmap(pic)
        top = QtWidgets.QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(logo)
        top.addWidget(label(NAME, "name"))
        top.addStretch(1)
        self.gear = self._tool(X.GEAR, "Settings", lambda: self._page(1))
        top.addWidget(self.gear)
        box.addLayout(top)

        face = QtWidgets.QVBoxLayout()
        face.setContentsMargins(0, 48, 0, 34)
        face.setSpacing(12)
        how = QtWidgets.QHBoxLayout()
        how.setSpacing(10)
        how.addStretch(1)
        for text, kind in (("Hold", "hero"), ("Caps Lock", "cap"), ("and speak", "hero")):
            how.addWidget(label(text, kind), 0, Qt.AlignVCenter)
        how.addStretch(1)
        face.addLayout(how)
        self.state = label("", "soft", wrap=True)
        self.state.setAlignment(Qt.AlignHCenter)
        face.addWidget(self.state)
        box.addLayout(face)

        hello = QtWidgets.QWidget()  # shown until the first request
        mid = QtWidgets.QVBoxLayout(hello)
        mid.setContentsMargins(0, 4, 0, 0)
        mid.setSpacing(2)
        for idea in EXAMPLES:
            b = QtWidgets.QPushButton(f"“{idea}”", objectName="idea", cursor=Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, t=idea: (self.line.setText(t), self.line.setFocus()))
            mid.addWidget(b, 0, Qt.AlignHCenter)
        mid.addStretch(1)

        rows = QtWidgets.QWidget(objectName="rows")
        self.rows = QtWidgets.QVBoxLayout(rows)
        self.rows.setContentsMargins(0, 0, 0, 12)
        self.rows.setSpacing(0)
        self.rows.addStretch(1)
        self.scroll = QtWidgets.QScrollArea(objectName="scroll", widgetResizable=True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setAccessibleName("What was done since the start")
        self.scroll.setWidget(rows)
        self.middle = QtWidgets.QStackedLayout()
        self.middle.addWidget(hello)
        self.middle.addWidget(self.scroll)
        box.addLayout(self.middle, 1)

        self.ask = QtWidgets.QFrame(objectName="ask")
        row = QtWidgets.QHBoxLayout(self.ask)
        row.setContentsMargins(18, 7, 7, 7)
        self.line = QtWidgets.QLineEdit(placeholderText="Or type what you want done")
        self.line.setAccessibleName("Request")
        self.line.installEventFilter(self)
        self.line.returnPressed.connect(self._ask)
        self.line.textChanged.connect(lambda _: self._button())
        self.send = QtWidgets.QPushButton(objectName="send", cursor=Qt.PointingHandCursor)
        self.send.setFixedSize(40, 40)
        self.send.clicked.connect(lambda: self.stopped.emit() if self.busy_now else self._ask())
        row.addWidget(self.line, 1)
        row.addWidget(self.send)
        box.addWidget(self.ask)
        self._button()
        return page

    def _settings(self, settings: Settings, mics: list[str]) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        box = QtWidgets.QVBoxLayout(page)
        box.setContentsMargins(24, 12, 24, 24)
        box.setSpacing(20)
        top = QtWidgets.QHBoxLayout()
        top.setSpacing(8)
        self.back = self._tool(X.BACK, "Back", lambda: self._page(0))
        top.addWidget(self.back)
        top.addWidget(label("Settings", "title"))
        top.addStretch(1)
        box.addLayout(top)

        self.mic = QtWidgets.QComboBox()
        self.mic.setAccessibleName("Microphone")
        self.mic.addItem("Automatic", "")
        for m in mics:
            self.mic.addItem(m, m)
        self.mic.setCurrentIndex(max(0, next((i for i in range(1, self.mic.count()) if settings["mic"] and settings["mic"].lower() in self.mic.itemData(i).lower()), 0)))
        self.mic.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.mic.setMinimumContentsLength(12)
        self.mic.activated.connect(lambda _: self.mic_chosen.emit(self.mic.currentData()))
        self.words = QtWidgets.QPushButton("Edit", objectName="plain", cursor=Qt.PointingHandCursor)
        self.words.setAccessibleName("Edit names and words")
        self.words.clicked.connect(self._words)
        box.addWidget(self._group("Voice", [
            ("Microphone", "Automatic uses the laptop's own. Bluetooth ones sound like a phone call.", self.mic),
            ("Names and words", "One per line, for names it mishears. Used from the next start.", self.words)]))
        self.careful = Switch("Ask before every step", settings["ask_every"])
        self.careful.toggled.connect(self.ask_every)
        self.diary = Switch("Keep a problem log", settings["problem_log"])
        self.diary.toggled.connect(self.log_wanted)
        self.boot = Switch("Start with Windows", STARTUP.exists())
        self.boot.toggled.connect(self._boot)
        self.model = Switch("Keep the model loaded", True)
        self.model.toggled.connect(self.model_wanted)
        box.addWidget(self._group("Behaviour", [
            ("Ask before every step", "It always asks before sending, paying or deleting.", self.careful),
            ("Start with Windows", "Waits quietly next to the clock.", self.boot),
            ("Keep the model loaded", "Turn off to free the graphics card, say for a game.", self.model),
            ("Keep a problem log", "Saves your words and the text on screen, on this laptop only, so mistakes can be fixed.", self.diary)]))
        box.addStretch(1)
        return page

    def _group(self, title: str, rows: list) -> QtWidgets.QWidget:
        out = QtWidgets.QWidget()
        box = QtWidgets.QVBoxLayout(out)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(2)
        box.addWidget(label(title, "head"))
        card = QtWidgets.QFrame()
        inner = QtWidgets.QVBoxLayout(card)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(0)
        for i, (name, why, control) in enumerate(rows):
            if i:
                rule = QtWidgets.QFrame(objectName="rule")
                rule.setFixedHeight(1)
                inner.addWidget(rule)
            row, words = QtWidgets.QHBoxLayout(), QtWidgets.QVBoxLayout()
            row.setContentsMargins(0, 12, 0, 12)
            row.setSpacing(14)
            words.setSpacing(2)
            words.addWidget(label(name, "strong"))
            words.addWidget(label(why, "soft", wrap=True))
            row.addLayout(words, 1)
            row.addWidget(control, 0, Qt.AlignVCenter)
            inner.addLayout(row)
        box.addWidget(card)
        return out

    def _tool(self, glyph: str, name: str, do) -> QtWidgets.QPushButton:
        b = QtWidgets.QPushButton(glyph, objectName="tool", toolTip=name, cursor=Qt.PointingHandCursor)
        b.setAccessibleName(name)
        b.setFixedSize(36, 36)
        b.clicked.connect(do)
        return b

    # ------------------------------------------------------------ keeping it current
    def _dress(self) -> None:
        look = QtGui.QPalette()
        look.setColor(QtGui.QPalette.PlaceholderText, QtGui.QColor(X.SOFT))
        look.setColor(QtGui.QPalette.Window, QtGui.QColor(X.INK))
        self.setPalette(look)
        self.setStyleSheet(STYLE)
        h, rgb = ctypes.c_void_p(int(self.winId())), QtGui.QColor(X.INK)
        for key, value in ((20, 1), (35, rgb.red() | rgb.green() << 8 | rgb.blue() << 16)):  # dark title bar, its colour
            ctypes.windll.dwmapi.DwmSetWindowAttribute(h, key, ctypes.byref(ctypes.c_int(value)), 4)
        # The name and icon are in the window already, so the title bar leaves them out. The taskbar still has them.
        ctypes.windll.uxtheme.SetWindowThemeAttribute(h, 1, ctypes.byref((ctypes.c_uint * 2)(3, 3)), 8)

    def resizeEvent(self, _) -> None:
        tall = min(Stage.TALL, self.height())
        self.stage.setGeometry(0, self.height() - tall, self.width(), tall)
        self.stage.lower()

    def eventFilter(self, thing, e) -> bool:
        if thing is self.line and e.type() in (QtCore.QEvent.FocusIn, QtCore.QEvent.FocusOut):
            self.ask.setProperty("on", e.type() == QtCore.QEvent.FocusIn)
            self.ask.style().polish(self.ask)
        return False

    def _page(self, n: int) -> None:
        self.pages.setCurrentIndex(n)
        (self.back if n else self.line).setFocus()

    def _button(self) -> None:
        self.send.setText(X.STOP if self.busy_now else X.SEND)
        self.send.setAccessibleName("Stop" if self.busy_now else "Send")
        self.send.setToolTip("Stop" if self.busy_now else "Send")
        self.send.setEnabled(self.busy_now or bool(self.line.text().strip()))

    def busy(self, on: bool) -> None:
        self.busy_now = on
        self._button()
        self.stage.turn("thinking" if on else RESTING.get(self.last[0], "failed"))

    def _ask(self) -> None:
        text = self.line.text().strip()
        if text and not self.busy_now:
            self.line.clear()
            self.away()
            QtCore.QTimer.singleShot(250, lambda: self.asked.emit(text))

    def away(self) -> None:
        """Out of the way, so that the window the request is about is in front again."""
        self.showMinimized()

    def _words(self) -> None:
        own = DATA / "names.txt"
        own.touch()  # Notepad would ask whether to create it
        subprocess.Popen(["notepad.exe", str(own)])

    def _boot(self, on: bool) -> None:
        try:
            shortcut(STARTUP, "--gpu --hidden") if on else STARTUP.unlink(missing_ok=True)
        except Exception as e:
            self.show_state("failed", f"Could not change that: {e}")

    def show_state(self, state: str, text: str) -> None:
        """state: loading, ready, off or failed."""
        self.last = state, text
        if not self.busy_now:
            self.stage.turn(RESTING.get(state, "failed"))
        self.state.setText(text)
        self.model.blockSignals(True)
        self.model.setChecked(state in ("ready", "loading"))
        self.model.blockSignals(False)
        self.model._moved(float(self.model.isChecked()))
        self.model.setEnabled(state != "loading")

    def add(self, said: str, result: str, ok: bool) -> None:
        self.busy(False)
        self.middle.setCurrentIndex(1)
        card = QtWidgets.QFrame()
        row = QtWidgets.QHBoxLayout(card)
        row.setContentsMargins(4, 11, 4, 11)
        row.setSpacing(12)
        sign = label(X.CHECK if ok else X.CROSS, "ok" if ok else "bad")
        sign.setAccessibleName("Done" if ok else "Not done")
        row.addWidget(sign, 0, Qt.AlignTop)
        words = QtWidgets.QVBoxLayout()
        words.setSpacing(3)
        words.addWidget(label(said[:1].upper() + said[1:], "strong", wrap=True))
        words.addWidget(label(result, "soft", wrap=True))
        row.addLayout(words, 1)
        self.rows.insertWidget(0, card)
        while self.rows.count() > 51:  # the last one is the empty space below
            self.rows.takeAt(50).widget().deleteLater()
        self.scroll.verticalScrollBar().setValue(0)

    def open(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self._page(0)

    def closeEvent(self, e: QtGui.QCloseEvent) -> None:
        self.closed.emit()
