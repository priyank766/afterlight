"""What the user sees while a request runs: a piece of glass with a light in it, drawings on the screen, and cards with buttons.

The canvas is click-through and never takes focus. Every window here is hidden from screen capture, so
the agent does not read or OCR its own drawings. Cards are built only from code, never by the model.
When nothing is going on, nothing is shown.
"""
from __future__ import annotations

import ctypes

from PySide6 import QtCore, QtGui, QtWidgets

from . import theme as X

Qt = QtCore.Qt
WORKING, ASKING = ("thinking", "acting"), ("waiting", "asking")


def _harden(win: QtWidgets.QWidget, click_through: bool) -> None:
    h = int(win.winId())
    u = ctypes.windll.user32
    ctypes.WinDLL("user32").SetWindowDisplayAffinity(ctypes.c_void_p(h), 0x11)  # WDA_EXCLUDEFROMCAPTURE
    u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    style = u.GetWindowLongPtrW(ctypes.c_void_p(h), -20) | 0x08000000 | 0x80  # NOACTIVATE | TOOLWINDOW
    style |= 0x80000  # LAYERED
    style = style | 0x20 if click_through else style & ~0x20  # TRANSPARENT: clicks land on what is behind
    u.SetWindowLongPtrW(ctypes.c_void_p(h), -20, style)


FLAGS = Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus


class Canvas(QtWidgets.QWidget):
    """Boxes, arrows and notes over the whole screen."""

    def __init__(self) -> None:
        super().__init__(None, FLAGS | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setGeometry(QtGui.QGuiApplication.primaryScreen().geometry())
        self.marks: list[tuple[QtCore.QRectF, str, str]] = []
        self.edge: str | None = None

    def add(self, rect, note: str, color: str) -> None:
        k = self.devicePixelRatioF()  # physical pixels to Qt's logical ones
        r = QtCore.QRectF(rect[0] / k, rect[1] / k, (rect[2] - rect[0]) / k, (rect[3] - rect[1]) / k)
        self.marks.append((r.adjusted(-5, -5, 5, 5), note, color))
        self.update()

    def _shine(self, p: QtGui.QPainter) -> None:
        """A soft light along the edges of the screen: something is working here."""
        w, h, deep = self.width(), self.height(), 34
        warm = self.edge == X.AMBER
        low, high = (QtGui.QColor(255, 150, 40), QtGui.QColor(255, 196, 107)) if warm else (QtGui.QColor(30, 225, 185), QtGui.QColor(70, 105, 255))
        for area, a, b, c in ((QtCore.QRectF(0, 0, w, deep), (0, 0), (0, deep), high), (QtCore.QRectF(0, h - deep, w, deep), (0, h), (0, h - deep), low),
                              (QtCore.QRectF(0, 0, deep, h), (0, 0), (deep, 0), low), (QtCore.QRectF(w - deep, 0, deep, h), (w, 0), (w - deep, 0), high)):
            g = QtGui.QLinearGradient(*a, *b)
            for at, alpha in ((0, 150), (.08, 105), (.35, 38), (1, 0)):
                g.setColorAt(at, QtGui.QColor(c.red(), c.green(), c.blue(), alpha))
            p.fillRect(area, g)

    def paintEvent(self, _) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        if self.edge:
            self._shine(p)
        p.setFont(X.font(15))
        for r, note, color in self.marks:
            c = QtGui.QColor(color)
            p.setBrush(Qt.NoBrush)
            for wide, alpha in ((16, 18), (10, 34), (5, 80)):
                p.setPen(QtGui.QPen(QtGui.QColor(c.red(), c.green(), c.blue(), alpha), wide))
                p.drawRoundedRect(r, 10, 10)
            p.setPen(QtGui.QPen(c.lighter(112), 2))
            p.drawRoundedRect(r, 10, 10)
            if not note:
                continue
            size = p.fontMetrics().boundingRect(QtCore.QRect(0, 0, 340, 400), Qt.TextWordWrap, note).size()
            w, h = size.width() + 36, size.height() + 24
            below = r.bottom() + h + 26 < self.height()
            x = min(max(12.0, r.center().x() - w / 2), self.width() - w - 12.0)
            y = r.bottom() + 18 if below else max(12.0, r.top() - h - 18)
            tip = min(max(x + 24, r.center().x()), x + w - 24)
            edge, point = (y + 1, y - 8) if below else (y + h - 1, y + h + 8)
            tail = QtGui.QPainterPath(QtCore.QPointF(tip - 9, edge))
            tail.lineTo(tip, point)
            tail.lineTo(tip + 9, edge)
            tail.closeSubpath()
            bubble = QtGui.QPainterPath()
            bubble.addRoundedRect(QtCore.QRectF(x, y, w, h), 16, 16)
            p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 46), 1))
            p.setBrush(QtGui.QColor(X.INK))
            p.drawPath(bubble.united(tail))
            p.setPen(QtGui.QColor(X.TEXT))
            p.drawText(QtCore.QRectF(x + 18, y + 12, w - 36, h - 24), Qt.TextWordWrap, note)


class Bar(QtWidgets.QWidget):
    """The glass. It opens from its middle, the light in it follows the voice and the work, and it closes again."""

    answered = QtCore.Signal(str)
    WIDE, EDGE, ROUND = 440, 36, 30

    def __init__(self) -> None:
        super().__init__(None, FLAGS)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet(f"""
            QLabel {{ color: {X.TEXT}; font: 600 16px {X.SHOW}; background: transparent; }}
            #sub {{ color: {X.SOFT}; font: 400 13px {X.SANS}; }}
            #sign {{ font: 15px {X.ICONS}; }}
            #key {{ color: {X.SOFT}; font: 400 12px {X.SANS}; }}
            QPushButton {{ color: {X.TEXT}; background: rgba(255,255,255,26); border: 1px solid rgba(255,255,255,30); border-radius: 14px; padding: 11px 18px; font: 600 14px {X.SANS}; }}
            QPushButton:hover {{ background: rgba(255,255,255,46); }} QPushButton:pressed {{ background: rgba(255,255,255,16); }}
            QPushButton#yes {{ background: {X.TEXT}; border-color: {X.TEXT}; color: {X.INK}; }} QPushButton#yes:hover {{ background: #FFFFFF; }}""")
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(self.EDGE, 12, self.EDGE, self.EDGE + 8)  # room for the shadow
        outer.setSizeConstraint(QtWidgets.QLayout.SetFixedSize)
        self.inside = QtWidgets.QWidget()
        self.inside.setFixedWidth(self.WIDE)
        self.veil = QtWidgets.QGraphicsOpacityEffect(self.inside, enabled=False)
        self.inside.setGraphicsEffect(self.veil)
        outer.addWidget(self.inside)
        self.box = QtWidgets.QVBoxLayout(self.inside)
        self.box.setSpacing(16)
        row, words = QtWidgets.QHBoxLayout(), QtWidgets.QVBoxLayout()
        row.setSpacing(10)
        words.setSpacing(3)
        self.sign, self.main, self.sub = QtWidgets.QLabel(objectName="sign"), QtWidgets.QLabel(), QtWidgets.QLabel(objectName="sub")
        self.key = QtWidgets.QLabel("Esc Esc to stop", objectName="key")
        for lab in (self.main, self.sub):
            lab.setTextFormat(Qt.PlainText)  # screen text must never be rendered as markup
            lab.setWordWrap(True)
            words.addWidget(lab)
        row.addWidget(self.sign, 0, Qt.AlignTop)
        row.addLayout(words, 1)
        row.addWidget(self.key, 0, Qt.AlignTop)
        self.box.addLayout(row)
        self.buttons = QtWidgets.QGridLayout()
        self.buttons.setSpacing(8)
        self.box.addLayout(self.buttons)
        self.light, self.level, self.shade = X.Light(floor=.80, veil=.72), lambda: 0.0, None
        self.clock = QtCore.QTimer(self, interval=28)
        self.clock.timeout.connect(self._tick)
        self.open = QtCore.QVariantAnimation(self)
        self.open.valueChanged.connect(self._opened)
        self.open.finished.connect(lambda: self.hide() if self.open.endValue() == 0.0 else self.veil.setEnabled(False))
        self.v, self.going = 0.0, 0.0
        self._room(False)

    def _room(self, cards: bool) -> None:
        self.box.setContentsMargins(24, 20, 24, 26 if cards else 46)  # the light lies below the words

    def show_state(self, state: str, text: str, sub: str = "") -> None:
        self.light.state = state
        if not X.moving():
            self.light.settle()
        sign = {"done": (X.CHECK, X.MINT), "failed": (X.CROSS, X.RED)}.get(state)
        self.sign.setVisible(bool(sign))
        if sign:
            self.sign.setText(sign[0])
            self.sign.setStyleSheet(f"color: {sign[1]}; padding-top: 3px;")
        self.main.setText(text)
        self.sub.setText(sub)
        self.sub.setVisible(bool(sub))
        self.key.setVisible(state in WORKING)
        self._place()

    def set_buttons(self, options: list[str], primary: bool) -> None:
        while self.buttons.count():
            w = self.buttons.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        stacked = len(options) > 2 or any(len(o) > 22 for o in options)  # names to choose from read better as a list
        for i, o in enumerate(options):
            b = QtWidgets.QPushButton(o.replace("&", "&&"), objectName="yes" if primary and i == 0 else "")
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, o=o: self.answered.emit(o))
            self.buttons.addWidget(b, i if stacked else 0, 0 if stacked else i)
        self._room(bool(options))
        self.light.floor = .97 if options else .80  # under a card the light lies along the bottom edge
        _harden(self, not options)  # only a card takes clicks; otherwise the bar must not block tabs under it
        if options or self.isVisible() and self.going:
            self._place()

    def _place(self) -> None:
        for lab in (self.main, self.sub):  # a wrapped label only knows its height once it knows its width
            lab.setMinimumHeight(0)
        self.layout().activate()
        self.adjustSize()
        g = QtGui.QGuiApplication.primaryScreen().availableGeometry()
        self.move(g.center().x() - self.width() // 2, g.top())
        if not self.isVisible() or not self.going:
            self._to(1.0)
            self.show()
        if X.moving():
            self.clock.start()
        self.update()

    def _to(self, end: float) -> None:
        self.open.stop()
        self.going = end
        if not X.moving():
            self._opened(end)
            self.veil.setEnabled(False)
            return self.setVisible(bool(end))
        self.open.setDuration(380 if end else 240)
        self.open.setEasingCurve(QtCore.QEasingCurve.OutExpo if end else QtCore.QEasingCurve.InCubic)
        self.open.setStartValue(self.v if self.isVisible() else 0.0)
        self.open.setEndValue(end)
        self.veil.setEnabled(True)
        self.open.start()

    def _opened(self, v: float) -> None:
        self.v = v
        self.veil.setOpacity(max(0.0, (v - .55) / .45))
        self.setWindowOpacity(min(1.0, v * 2.2))
        self.update()

    def leave(self) -> None:
        if self.isVisible() and self.going:
            self._to(0.0)

    def _tick(self) -> None:
        if not self.isVisible():
            return self.clock.stop()
        self.light.step(self.level())
        self.update()

    def _shadow(self, size: QtCore.QSize) -> QtGui.QPixmap:
        if self.shade is None or self.shade.size() != size:
            self.shade = QtGui.QPixmap(size)
            self.shade.fill(Qt.transparent)
            p = QtGui.QPainter(self.shade)
            p.setRenderHint(QtGui.QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(QtGui.QColor(0, 0, 0, 3))
            r = QtCore.QRectF(0, 0, size.width(), size.height()).adjusted(self.EDGE, 12, -self.EDGE, -self.EDGE - 8).translated(0, 9)
            for i in range(1, 33):  # many faint layers, closer together near the glass
                k = 27 * (i / 32) ** 1.6
                p.drawRoundedRect(r.adjusted(-k, -k, k, k), self.ROUND + k, self.ROUND + k)
            p.end()
        return self.shade

    def paintEvent(self, _) -> None:
        full = QtCore.QRectF(self.inside.geometry())
        p = QtGui.QPainter(self)
        if self.v > .9:
            p.setOpacity((self.v - .9) * 10)
            p.drawPixmap(0, 0, self._shadow(self.size()))
            p.setOpacity(1)
        w, h = full.width() * (.34 + .66 * self.v), full.height() * (.55 + .45 * self.v)
        now = QtCore.QRectF(full.center().x() - w / 2, full.top(), w, h)
        self.light.paint(p, now, min(self.ROUND, h / 2), .97)


class Overlay(QtCore.QObject):
    """Safe to call from any thread: every method hops to the UI thread through a signal."""

    _call = QtCore.Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.canvas, self.bar = Canvas(), Bar()
        self._call.connect(lambda f: f(), Qt.QueuedConnection)
        self.on_answer = lambda text: None
        self.bar.answered.connect(lambda t: self.on_answer(t))
        self.canvas.show()
        _harden(self.canvas, True)
        _harden(self.bar, True)
        self.timer = QtCore.QTimer(singleShot=True)
        self.timer.timeout.connect(self._idle)

    def _idle(self) -> None:
        self.canvas.marks.clear()
        self.canvas.edge = None
        self.canvas.update()
        self.bar.leave()

    def shut(self) -> None:
        """The app is closing: leave nothing on the screen, not even for the moment it takes to quit."""
        self.timer.stop()
        self.canvas.hide()
        self.bar.hide()

    def status(self, state: str, text: str, sub: str = "", hold_ms: int = 0) -> None:
        def go():
            self.timer.stop()
            edge = X.MINT if state in WORKING else X.AMBER if state in ASKING else None
            if edge != self.canvas.edge:
                self.canvas.edge = edge
                self.canvas.update()
            self.bar.show_state(state, text, sub)
            if hold_ms:
                self.timer.start(hold_ms)
        self._call.emit(go)

    def mark(self, rect, note: str = "", color: str = X.MINT) -> None:
        self._call.emit(lambda: self.canvas.add(rect, note, color))

    def clear(self) -> None:
        def go():
            self.canvas.marks.clear()
            self.canvas.update()
        self._call.emit(go)

    def card(self, state: str, text: str, options: list[str], sub: str = "", primary: bool = False) -> None:
        self.status(state, text, sub)
        self._call.emit(lambda: self.bar.set_buttons(options, primary))

    def close_card(self) -> None:
        self._call.emit(lambda: self.bar.set_buttons([], False))
